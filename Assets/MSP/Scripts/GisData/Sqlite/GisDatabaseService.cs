using System;
using System.IO;
using SQLite;
using UnityEngine;

namespace MSP.Scripts.GisData
{
	/// <summary>
	/// Owns the lifecycle of the local GIS SQLite database: resolving its file path,
	/// opening/closing the connection, and creating the Phase A schema (dataset_info,
	/// layers, raster_layers, vector_objects). This service does not read or write any
	/// actual GIS data itself - that is the responsibility of the writers and data
	/// sources built on top of it (SqliteGisDatasetWriter, SqliteLayerPayloadProvider).
	///
	/// Requires SqliteRuntimeBootstrap to have registered the SQLitePCL provider
	/// before Open() is called (handled automatically via
	/// RuntimeInitializeOnLoadMethod).
	/// </summary>
	public class GisDatabaseService : IDisposable
	{
		public const int SchemaVersion = 1;

		private const string DefaultDatabaseFileName = "gisdata.db";

		private SQLiteConnection m_connection;

		public string DatabasePath { get; }
		public SQLiteConnection Connection => m_connection;
		public bool IsOpen => m_connection != null;

		public GisDatabaseService(string a_databasePath = null)
		{
			DatabasePath = a_databasePath ?? Path.Combine(Application.persistentDataPath, DefaultDatabaseFileName);
		}

		/// <summary>
		/// Opens (creating if necessary) the database file at DatabasePath and ensures
		/// the Phase A schema tables exist. Safe to call multiple times; subsequent
		/// calls are a no-op while already open.
		/// </summary>
		public void Open()
		{
			if (IsOpen)
				return;

			m_connection = new SQLiteConnection(DatabasePath);

			//Write-ahead logging lets clients keep fetching layers while an upload is being
			//written (readers do not block on the writer). The mode is stored in the file.
			string journalMode = m_connection.ExecuteScalar<string>("PRAGMA journal_mode=WAL");
			if (!string.Equals(journalMode, "wal", StringComparison.OrdinalIgnoreCase))
				Debug.LogWarning($"[GisDatabaseService] Could not enable WAL mode (journal_mode = {journalMode}); layer uploads may briefly block layer fetches.");

			CreateSchema();
		}

		private void CreateSchema()
		{
			m_connection.CreateTable<DatasetInfoRow>();
			m_connection.CreateTable<LayerRow>();
			m_connection.CreateTable<RasterLayerRow>();
			m_connection.CreateTable<VectorObjectRow>();
		}

		public void Close()
		{
			if (!IsOpen)
				return;

			m_connection.Close();
			m_connection.Dispose();
			m_connection = null;
		}

		public void Dispose()
		{
			Close();
		}
	}
}
