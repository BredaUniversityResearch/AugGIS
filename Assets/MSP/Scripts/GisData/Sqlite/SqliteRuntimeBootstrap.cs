using System;
using UnityEngine;

namespace MSP.Scripts.GisData
{
	/// <summary>
	/// Registers the SQLitePCL provider exactly once at process start-up, before any
	/// SQLiteConnection is opened anywhere in the game. Binds to the system sqlite3
	/// library (SQLite3Provider_sqlite3) first, because the bundled native provider
	/// (SQLite3Provider_e_sqlite3) crashes; it is only the fallback where no system
	/// library exists. This replaces the
	/// provider-registration responsibility previously prototyped in
	/// LogSqliteCompilationOptions.
	/// </summary>
	public static class SqliteRuntimeBootstrap
	{
		private static bool s_initialised;

		[RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSceneLoad)]
		private static void InitialiseSqliteProvider()
		{
			EnsureInitialised();
		}

		/// <summary>
		/// Registers the SQLitePCL provider if it has not been registered yet. The
		/// RuntimeInitializeOnLoadMethod above only fires once Play mode (or a build)
		/// actually starts - it never runs for Editor-only tooling used outside Play
		/// mode (e.g. GisSqliteImportProofWindow). Call this explicitly from such
		/// tooling instead of broadening when/how the automatic initialisation fires,
		/// so the live app's start-up behaviour is left untouched.
		/// </summary>
		public static void EnsureInitialised()
		{
			if (s_initialised)
				return;

			Debug.Log("Initializing SQLite provider.");
#if USE_SQLITEPCL_RAW
        Debug.Log("sqlite-net: Using SQLitePCL raw provider.");
#endif
#if NO_SQLITEPCL_RAW_BATTERIES
			Debug.Log("sqlite-net: do not automatically load SQLitePCL raw batteries.");
#endif

			try
			{
				Debug.Log("Attempting to initialize system sqlite3 provider.");
				SQLitePCL.raw.SetProvider(new SQLitePCL.SQLite3Provider_sqlite3());
				Debug.Log($"sqlite3 provider initialized, version: {SQLitePCL.raw.sqlite3_libversion().utf8_to_string()}");
			}
			catch (System.Exception ex)
			{
				Debug.Log($"No system level sqlite3 library available, trying shipped provider.");
				try
				{
					SQLitePCL.raw.SetProvider(new SQLitePCL.SQLite3Provider_e_sqlite3());
					Debug.Log($"shipped sqlite3 provider initialized, version: {SQLitePCL.raw.sqlite3_libversion().utf8_to_string()}");
				}
				catch (System.Exception ex2)
				{
					Debug.LogError($"Failed to initialize shipped sqlite3 provider: {ex2.Message}");
					Debug.LogError("SQLite initialization failed completely.");
					//Not marked as initialised, so the next caller tries again and logs why
					return;
				}
			}
			s_initialised = true;
		}
	}
}
