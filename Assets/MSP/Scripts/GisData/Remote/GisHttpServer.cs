using System;
using System.Collections.Concurrent;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using UnityEngine;
using WatsonWebserver.Core;
using WatsonWebserver.Lite;

namespace MSP.Scripts.GisData
{
	/// <summary>
	/// Host-side, read-only HTTP API for fetching individual layers:
	///   GET /dataset                     -> JSON dataset info (projection, coordinates, metadata)
	///   GET /layers/{id}                 -> JSON manifest (see ILayerPayloadProvider)
	///   GET /layers/{id}/assets/{key}    -> raw asset bytes with its Content-Type
	///   POST /layers                     -> upload a layer (vector: converted and stored, see LayerUploadReceiver)
	/// The API is identical for every layer kind; what a layer contains is the
	/// provider's and the client's business. Handlers run on thread-pool threads.
	/// No authentication: intended for the local network session only.
	/// </summary>
	public class GisHttpServer : IDisposable
	{
		public const ushort DefaultPort = 50124;
		private const string PortEnvironmentVariable = "MSPXRHttpPort";

		private readonly ILayerPayloadProvider[] m_providers;
		private readonly GpkgLayerStore m_layerStore;
		private readonly ushort m_port;
		private WebserverLite m_server;
		private long m_maxUploadBytes;

		public bool IsRunning => m_server != null && m_server.IsListening;

		/// <summary>
		/// Ids of uploaded layers that are fully in the database and not yet added to the session.
		/// Filled on the upload thread, emptied on the main thread (WorldManager).
		/// </summary>
		public readonly ConcurrentQueue<int> StoredUploads = new ConcurrentQueue<int>();

		public bool TryGetManifest(int a_layerId, out JObject a_manifest)
		{
			foreach (ILayerPayloadProvider provider in m_providers)
			{
				if (provider.TryGetManifest(a_layerId, out a_manifest))
				{
					return true;
				}
			}
			a_manifest = null;
			return false;
		}

		public GisHttpServer(ILayerPayloadProvider[] a_provider, GpkgLayerStore a_layerStore, ushort a_port)
		{
			m_providers = a_provider;
			m_layerStore = a_layerStore;
			m_port = a_port;
		}

		public static ushort ResolvePort()
		{
			string portEnv = Utils.GetEnvironmentVariable(PortEnvironmentVariable);
			return string.IsNullOrEmpty(portEnv) ? DefaultPort : ushort.Parse(portEnv);
		}

		public void Start()
		{
			if (m_server != null)
				return;

			try
			{
				//Watson.Lite uses a TCP listener, 0.0.0.0 = listen on all interfaces
				WebserverSettings settings = new WebserverSettings("0.0.0.0", m_port);
				m_maxUploadBytes = LayerUploadReceiver.ResolveMaxBytes();
				settings.IO.MaxRequestBodySize = m_maxUploadBytes;
				m_server = new WebserverLite(settings, HandleNotFound);
				m_server.Routes.PreAuthentication.Static.Add(HttpMethod.POST, "/layers", HandleUpload);
				m_server.Routes.PreAuthentication.Static.Add(HttpMethod.GET, "/layers", HandleLayerList);
				m_server.Routes.PreAuthentication.Static.Add(HttpMethod.GET, "/dataset", HandleDatasetInfo);
				m_server.Routes.PreAuthentication.Parameter.Add(HttpMethod.GET, "/layers/{id}", HandleManifest);
				m_server.Routes.PreAuthentication.Parameter.Add(HttpMethod.GET, "/layers/{id}/assets/{key}", HandleAsset);
				m_server.Start();

				Debug.Log($"[GisHttpServer] Listening on port {m_port}");
			}
			catch (Exception exception)
			{
				Debug.LogError($"[GisHttpServer] Failed to start on port {m_port}: {exception}");
				m_server?.Dispose();
				m_server = null;
			}
		}

		public void Stop()
		{
			if (m_server == null)
				return;

			try
			{
				m_server.Stop();
				m_server.Dispose();
			}
			catch (Exception exception)
			{
				Debug.LogError($"[GisHttpServer] Error while stopping: {exception}");
			}
			m_server = null;
		}

		public void Dispose()
		{
			Stop();
		}

		private async Task HandleLayerList(HttpContextBase a_context)
		{
			try
			{
				JArray layers = m_layerStore.ListLayerNames();
				a_context.Response.StatusCode = 200;
				a_context.Response.ContentType = "application/json";
				await a_context.Response.Send(layers.ToString(Formatting.None));
			}
			catch (Exception exception)
			{
				await SendError(a_context, exception);
			}
		}

		private async Task HandleDatasetInfo(HttpContextBase a_context)
		{
			try
			{
				foreach(ILayerPayloadProvider provider in m_providers)
				{
					if (provider.TryGetDatasetInfo(out JObject datasetInfo))
					{
						a_context.Response.StatusCode = 200;
						a_context.Response.ContentType = "application/json";
						await a_context.Response.Send(datasetInfo.ToString(Formatting.None));
						return;
					}
				}
				await SendText(a_context, 404, "Dataset not found");

			}
			catch (Exception exception)
			{
				await SendError(a_context, exception);
			}
		}

		private async Task HandleManifest(HttpContextBase a_context)
		{
			try
			{
				if (!TryParseLayerId(a_context, out int layerId))
				{
					await SendText(a_context, 400, "Invalid layer id");
					return;
				}

				foreach(ILayerPayloadProvider provider in m_providers)
				{
					if (provider.TryGetManifest(layerId, out JObject manifest))
					{
						a_context.Response.StatusCode = 200;
						a_context.Response.ContentType = "application/json";
						await a_context.Response.Send(manifest.ToString(Formatting.None));
						return;
					}
				}

				await SendText(a_context, 404, "Layer not found");
			}
			catch (Exception exception)
			{
				await SendError(a_context, exception);
			}
		}

		private async Task HandleAsset(HttpContextBase a_context)
		{
			try
			{
				if (!TryParseLayerId(a_context, out int layerId))
				{
					await SendText(a_context, 400, "Invalid layer id");
					return;
				}

				string assetKey = a_context.Request.Url.Parameters["key"];

				if (string.IsNullOrEmpty(assetKey))
				{
					await SendText(a_context, 404, "Asset not found");
					return;
				}
				foreach(ILayerPayloadProvider provider in m_providers)
				{
					if (provider.TryGetAsset(layerId, assetKey, out LayerAsset asset))
					{
						a_context.Response.StatusCode = 200;
						a_context.Response.ContentType = asset.ContentType;
						await a_context.Response.Send(asset.Bytes);
						return;
					}
				}
				await SendText(a_context, 404, "Asset not found");		
			}
			catch (Exception exception)
			{
				await SendError(a_context, exception);
			}
		}

		//Receives, converts and stores an uploaded layer, see LayerUploadReceiver
		private async Task HandleUpload(HttpContextBase a_context)
		{
			try
			{
				JObject summary = await LayerUploadReceiver.ReceiveAsync(a_context, m_maxUploadBytes, m_providers[0], m_layerStore);

				//The database write is complete here, so clients can fetch the layer once it is announced
				bool stored = summary.Value<bool>("stored");
				if (stored)
				{
					StoredUploads.Enqueue(summary.Value<int>("layerId"));
				}

				a_context.Response.StatusCode = 200;
				a_context.Response.ContentType = "application/json";
				await a_context.Response.Send(summary.ToString(Formatting.None));
			}
			catch (UploadRejectedException exception)
			{
				Debug.LogWarning($"[GisHttpServer] Upload rejected ({exception.StatusCode}): {exception.Message}");
				await SendText(a_context, exception.StatusCode, exception.Message);
			}
			catch (Exception exception)
			{
				await SendError(a_context, exception);
			}
		}

		private static Task HandleNotFound(HttpContextBase a_context)
		{
			return SendText(a_context, 404, "Not found");
		}

		private static bool TryParseLayerId(HttpContextBase a_context, out int a_layerId)
		{
			return int.TryParse(a_context.Request.Url.Parameters["id"], out a_layerId);
		}

		private static Task SendText(HttpContextBase a_context, int a_statusCode, string a_text)
		{
			a_context.Response.StatusCode = a_statusCode;
			a_context.Response.ContentType = "text/plain";
			return a_context.Response.Send(a_text);
		}

		private static Task SendError(HttpContextBase a_context, Exception a_exception)
		{
			Debug.LogError($"[GisHttpServer] Request {a_context.Request.Url.RawWithQuery} failed: {a_exception}");
			return SendText(a_context, 500, "Internal server error");
		}
	}
}
