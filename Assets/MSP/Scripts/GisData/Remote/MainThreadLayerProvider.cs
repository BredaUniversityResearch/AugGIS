using System;
using System.Collections.Concurrent;
using System.Threading;
using Newtonsoft.Json.Linq;

namespace MSP.Scripts.GisData
{
	/// <summary>
	/// Runs another provider's calls on Unity's main thread, for providers that read scene objects (the pen
	/// drawings, the placed tools). GisHttpServer calls providers from thread-pool threads, where Unity refuses
	/// GetComponent and transform. RunWaiting must be called every frame on the main thread.
	/// </summary>
	public class MainThreadLayerProvider : ILayerPayloadProvider
	{
		private const int WAIT_MILLISECONDS = 5000;

		private readonly ILayerPayloadProvider m_provider;
		private readonly int m_mainThreadId;
		private readonly ConcurrentQueue<Action> m_waiting = new ConcurrentQueue<Action>();

		/// <param name="a_provider">The provider to run on the main thread. Must be made on the main thread.</param>
		public MainThreadLayerProvider(ILayerPayloadProvider a_provider)
		{
			m_provider = a_provider;
			m_mainThreadId = Thread.CurrentThread.ManagedThreadId;
		}

		public bool TryGetDatasetInfo(out JObject a_datasetInfo)
		{
			JObject datasetInfo = null;
			bool found = false;
			RunOnMainThread(() => found = m_provider.TryGetDatasetInfo(out datasetInfo));
			a_datasetInfo = datasetInfo;
			return found;
		}

		public bool TryGetManifest(int a_layerId, out JObject a_manifest)
		{
			JObject manifest = null;
			bool found = false;
			RunOnMainThread(() => found = m_provider.TryGetManifest(a_layerId, out manifest));
			a_manifest = manifest;
			return found;
		}

		public bool TryGetAsset(int a_layerId, string a_assetKey, out LayerAsset a_asset)
		{
			LayerAsset asset = null;
			bool found = false;
			RunOnMainThread(() => found = m_provider.TryGetAsset(a_layerId, a_assetKey, out asset));
			a_asset = asset;
			return found;
		}

		/// <summary>Runs the calls the server threads are waiting on. Call once per frame on the main thread.</summary>
		public void RunWaiting()
		{
			while (m_waiting.TryDequeue(out Action call))
			{
				call();
			}
		}

		private void RunOnMainThread(Action a_call)
		{
			bool onMainThread = Thread.CurrentThread.ManagedThreadId == m_mainThreadId;
			if (onMainThread)
			{
				a_call();
				return;
			}

			ManualResetEventSlim done = new ManualResetEventSlim(false);
			Exception error = null;
			bool gaveUp = false;
			m_waiting.Enqueue(() =>
			{
				// The server thread already answered with a timeout, so the call's result would go nowhere
				if (Volatile.Read(ref gaveUp))
				{
					return;
				}
				try
				{
					a_call();
				}
				catch (Exception exception)
				{
					error = exception;
				}
				finally
				{
					done.Set();
				}
			});

			bool finished = done.Wait(WAIT_MILLISECONDS);
			if (!finished)
			{
				Volatile.Write(ref gaveUp, true);
				throw new TimeoutException("The main thread did not answer within " + WAIT_MILLISECONDS + " ms");
			}
			done.Dispose();
			if (error != null)
			{
				throw new InvalidOperationException("A layer provider failed on the main thread", error);
			}
		}
	}
}
