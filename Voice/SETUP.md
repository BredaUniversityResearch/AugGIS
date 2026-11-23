# Setting up AugGIS with voice

This guide takes you from a fresh clone of the `features/christopher` branch to talking to the
map on a Quest 3. It assumes Windows 11 and was last checked on 2026-11-09.

All commands are for PowerShell 7 (the Terminal app). Swap in your own paths wherever you see
`<you>` or `<laptop IP>`.

## Quick start

If you've done this before, or just want the order of things, here it is. Each step links to the
section that explains it.

1. `git clone --branch features/christopher --recurse-submodules https://github.com/BredaUniversityResearch/AugGIS.git` gets the code and the private plugins ([details](#3-clone-the-repos)).
2. `cd AugGIS\Voice` moves into the folder all the voice commands run from.
3. `Copy-Item .env.example .env; notepad .env` creates the keys file, where you fill in your keys ([details](#4-keys-file)).
4. `docker run --rm --gpus all ubuntu nvidia-smi` checks that Docker can use your graphics card ([details](#5-start-the-voice-stack)).
5. `docker volume create auggis-ollama` creates the storage for the models. You only do this once.
6. `docker compose -f voice-stack.yml up -d --build` builds and starts the containers. The first run downloads about 40 GB.
7. `docker compose -f voice-stack.yml exec llm ollama pull nomic-embed-text` downloads the model the layer search uses. Also only once.
8. `irm http://localhost:8080/health` checks that everything is up. Wait until it says `ready: True`.
9. `curl.exe -F 'text=hide bathymetry' -F 'layers=["Population","Bathymetry"]' http://localhost:8080/voice` sends a test sentence ([details](#6-test-it-without-a-headset)).
10. `Set-NetConnectionProfile -InterfaceAlias WiFi -NetworkCategory Private` sets your wifi to Private. Run it as administrator ([details](#7-network-and-firewall)).
11. `New-NetFirewallRule -DisplayName "AugGIS voice interface" -Direction Inbound -Action Allow -Profile Private -Protocol TCP -LocalPort 8080` lets the headsets reach the laptop. Also as administrator.
12. In Unity, build the `AndroidClientDev` and `WindowsServerDev` profiles to get the headset app and the server ([details](#8-build-the-headset-app-and-the-server)).
13. `& $adb install -r "C:\path\to\your.apk"` installs the app on the Quest ([details](#9-install-the-app-on-the-quest)).
14. `python layers.py download --name windfarmspoly --zip "C:\Users\<you>\Documents\AugGIS-session\windfarms.zip"` makes a config with one layer in it ([details](#10-make-a-config)).
15. `` Start-Process -FilePath "C:\path\to\AugGISServer.exe" -ArgumentList "-batchmode", "-nographics", "`"configUrl=C:\Users\<you>\Documents\AugGIS-session\windfarms.zip`"" -WindowStyle Hidden `` starts the server with that config ([details](#11-start-the-server)).
16. `Get-NetUDPEndpoint -LocalPort 50123` checks the server is running. One line back means it is.
17. `ipconfig | Select-String "IPv4"` shows your laptop's address, which you type on the headset.
18. On the Quest, go to Join Session, IP, enter `<laptop IP>:50123`, then pinch Record and talk ([details](#12-join-and-talk)).

## Contents

1. [How it fits together](#1-how-it-fits-together)
2. [What you need](#2-what-you-need)
3. [Clone the repos](#3-clone-the-repos)
4. [Keys file](#4-keys-file)
5. [Start the voice stack](#5-start-the-voice-stack)
6. [Test it without a headset](#6-test-it-without-a-headset)
7. [Network and firewall](#7-network-and-firewall)
8. [Build the headset app and the server](#8-build-the-headset-app-and-the-server)
9. [Install the app on the Quest](#9-install-the-app-on-the-quest)
10. [Make a config](#10-make-a-config)
11. [Start the server](#11-start-the-server)
12. [Join and talk](#12-join-and-talk)
13. [Day to day](#13-day-to-day)
14. [Command line tool and tests](#14-command-line-tool-and-tests)
15. [Troubleshooting](#15-troubleshooting)
16. [Where things are](#16-where-things-are)

## 1. How it fits together

Everything runs on one Windows laptop, and the headsets connect to it over wifi.

```
Quest 3 (AugGIS app) ──UDP 50123──> AugGIS server (runs the session, loads a config zip)
        │
        └──HTTP 8080──> interface ──> whisper   (speech to text, on the GPU)
                            │      ──> search    (online layer list and downloads)
                            │             └──> llm   (Ollama, for the search, on the GPU)
                            └──> BUas AI Assistants API (the language model, online)
```

The voice side is four Docker containers, defined in `Voice/voice-stack.yml`. The headset only
ever talks to `interface`, on port 8080. The others sit behind it.

The headset finds the voice service at the same address you used to join the session. That means
the containers have to run on the same laptop as the AugGIS server.

Once it's running, you can say things like "hide bathymetry", which changes the map for everyone
in the session. "Search for wind farms" lists matching layers from the team GeoServer and EMODnet
on your own panel. "Download the first one" downloads that layer on the laptop for the map's area
and tells you what came back. Downloaded layers don't show up on the map yet.

## 2. What you need

| What | Why | How to check |
| --- | --- | --- |
| Windows 11 | The server and these commands are Windows only | |
| An NVIDIA graphics card with 8 GB or more | Speech to text and the search model run on it. The containers won't start without one | `nvidia-smi` |
| Docker Desktop, using WSL 2 | Runs the containers | `docker --version` |
| About 50 GB of free disk | The Docker images are around 40 GB, plus the Unity project | |
| git | | `git --version` |
| Access to the `AugGIS_PrivatePlugins` repo | The Unity project won't compile without it | |
| Unity 6000.6.0f1 with Android Build Support (including OpenJDK and the SDK and NDK) and Windows Dedicated Server Build Support | Building the headset app and the server | Unity Hub, Installs |
| .NET SDK 10 | Only if you want to make configs from your own geodata | `dotnet --list-sdks` |
| Python 3.10 or newer | Only for the command line tool and the tests | `python --version` |
| A BUas AI Assistants account | The language model. Get keys at https://ai-assistants.buas.nl/ | |
| The team GeoServer's read-only login | Downloading layers from the team GeoServer. Ask the team. Search works without it | |
| A Quest 3 in developer mode, and a USB-C cable | Installing the app | |

## 3. Clone the repos

```powershell
cd C:\Users\<you>\Documents\GitHub
git clone --branch features/christopher --recurse-submodules https://github.com/BredaUniversityResearch/AugGIS.git
```

If `AugGIS\Assets\Plugins\PrivatePlugins` is empty afterwards, you didn't have access to the
private plugins yet. Once you do, run this from inside `AugGIS`:

```powershell
git submodule update --init --recursive
```

You only need the Config Tool if you want to build configs from your own geodata (see
[section 10](#10-make-a-config)):

```powershell
git clone --branch dev https://github.com/BredaUniversityResearch/AugGISConfigTool.git
```

## 4. Keys file

The containers read their keys from a file called `.env` in the `Voice` folder. Git ignores it,
so your keys stay on your machine.

```powershell
cd C:\Users\<you>\Documents\GitHub\AugGIS\Voice
Copy-Item .env.example .env
notepad .env
```

Fill in these four lines:

```
BUAS_USER_KEY=
BUAS_ASSISTANT_KEY=
GEOSERVER_USER=
GEOSERVER_PASSWORD=
```

- **BUAS_USER_KEY**: on ai-assistants.buas.nl, click your profile icon in the top right and
  choose View User Information.
- **BUAS_ASSISTANT_KEY**: create an assistant on the same site (any name works, the instructions
  get sent by our code). Then go to My AI Assistants, click the three dots on yours and choose
  Copy link. The key is the part after `/assistant/`.
- **GEOSERVER_USER / GEOSERVER_PASSWORD**: the team GeoServer's read-only login. If the password
  has a `$` in it, put it in single quotes. You can leave these empty; you just won't be able to
  download team GeoServer layers.

## 5. Start the voice stack

Start Docker Desktop and wait until it says the engine is running. Then check that Docker can see
your graphics card:

```powershell
docker run --rm --gpus all ubuntu nvidia-smi
```

You should see your card listed. If you get an error instead, update your NVIDIA driver and
restart Docker Desktop.

The first time, run these three from the `Voice` folder:

```powershell
docker volume create auggis-ollama
docker compose -f voice-stack.yml up -d --build
docker compose -f voice-stack.yml exec llm ollama pull nomic-embed-text
```

The first one creates a place to keep the models so they survive rebuilds. The second downloads
the images and starts everything. That's about 40 GB, plus a 1.6 GB speech model the first time
Whisper starts, so give it 20 to 40 minutes. The last one downloads the small model the layer
search needs.

Then check that everything is up:

```powershell
irm http://localhost:8080/health
```

You're looking for this:

```
interface        : ok
whisper          : ok
llm              : ok
search           : ok
catalogue_layers : 1315
geoserver_login  : True
ready            : True
```

Right after starting, it takes about 20 seconds before Whisper answers and the search has loaded
its layer list. If `geoserver_login` says `False`, the GeoServer lines in `.env` are empty.

## 6. Test it without a headset

You can send the same request the headset sends, either as typed text or as a recording:

```powershell
curl.exe -F 'text=hide bathymetry' -F 'layers=["Population","Bathymetry"]' http://localhost:8080/voice
curl.exe -F 'audio=@samples\test-hide-bathymetry.wav' -F 'layers=["Bathymetry","Shipping lanes"]' http://localhost:8080/voice
```

Both should come back with JSON that includes `"transcript"`, `"operations"` and `"reply"`. Keep
the single quotes. With double quotes PowerShell breaks the JSON and you get a 400.

To try a search and a download:

```powershell
curl.exe -F 'text=search for wind farms' http://localhost:8080/voice
curl.exe -F 'text=download the wind farms' -F 'region=3797132,3137432,3965925,3291676' http://localhost:8080/voice
```

The download answer has a `downloads` list with a line like
`Wind Farms (Polygons) (Human activities, EMODnet) downloads: 48 shapes, 51 objects. Putting downloaded layers on the map is coming soon.`

The first request after a start is slower because the models still have to load. It's worth
sending one before a demo.

## 7. Network and firewall

The laptop and the headsets need to be on the same wifi. On campus that's **iotroam**, not
eduroam. Windows also has to treat that network as Private, otherwise it blocks the headsets.

Check it with:

```powershell
Get-NetConnectionProfile
```

If `NetworkCategory` says `Public`, open a Terminal as administrator (right-click Start, Terminal
(Admin)) and run:

```powershell
Set-NetConnectionProfile -InterfaceAlias WiFi -NetworkCategory Private
```

While you're in the admin terminal, open port 8080 so the headsets can reach the voice service.
You only need to do this once:

```powershell
New-NetFirewallRule -DisplayName "AugGIS voice interface" -Direction Inbound -Action Allow -Profile Private -Protocol TCP -LocalPort 8080
```

The server gets its own firewall rule. Windows asks you the first time you start it; allow it on
Private networks.

To find your laptop's address:

```powershell
ipconfig | Select-String "IPv4"
```

A good check is to open `http://<laptop IP>:8080/health` in the headset's browser. If it shows
`"ready":true` there, the headset can reach the voice service. Getting an answer on `localhost` on
the laptop doesn't tell you that.

## 8. Build the headset app and the server

Open the `AugGIS` folder in Unity Hub with version 6000.6.0f1. The first time it opens it imports
everything, which can take half an hour or more. If you see errors about Sirenix or Clipper2, the
private plugins are missing (see [section 3](#3-clone-the-repos)).

The build profiles are in `Assets/Settings/Build Profiles/`. Use the `Dev` ones, because they keep
logging on.

**Headset app.** Go to File, Build Profiles, pick `AndroidClientDev`, click Switch Profile and
then Build. Save the apk somewhere outside the repo. Unity sometimes crashes right after switching
to Android. If it does, just open the project again and build; it works the second time.

**Server.** Same thing with `WindowsServerDev`. Build it into an empty folder outside the repo,
and keep everything in that folder together. `AugGISServer.exe` needs the other files next to it.

If you build from the command line with Unity closed, add
`-activeBuildProfile "Assets/Settings/Build Profiles/WindowsServerDev.asset"` (or the Android
one), because otherwise Unity uses whichever profile was active last.

## 9. Install the app on the Quest

Plug the headset in, put it on, and accept the Allow USB debugging prompt. Unity comes with its
own copy of adb. If you installed Unity in the default place:

```powershell
$adb = "C:\Program Files\Unity\Hub\Editor\6000.6.0f1\Editor\Data\PlaybackEngines\AndroidPlayer\SDK\platform-tools\adb.exe"
& $adb devices
& $adb install -r "C:\path\to\your.apk"
```

`devices` should show the headset as `device`. If it says `unauthorized`, look in the headset for
the USB debugging prompt. With two headsets plugged in, add `-s <serial>` after `& $adb` to pick
one.

If the install fails with `INSTALL_FAILED_UPDATE_INCOMPATIBLE`, the headset has an AugGIS build
from someone else on it. Uninstall that one first. This also clears its saved table setup.

```powershell
& $adb uninstall com.CradleBUas.AugGIS
```

The first time the app starts it asks for the microphone. Say Allow, otherwise voice won't hear
anything.

## 10. Make a config

The server needs a config zip: a zip with `config.json` in it and a `Rastermaps` folder for any
images. The config also sets the map's area, and spoken downloads use that same area. There are
two ways to make one.

**From online layers (easiest).** With the voice stack running, from the `Voice` folder:

```powershell
python layers.py download --name windfarmspoly --zip "C:\Users\<you>\Documents\AugGIS-session\windfarms.zip"
```

That gives you a config with just the EMODnet wind farms, for the Belgian coast. Save zips
outside the `Voice` folder so they can't end up in a commit by accident.
[Section 14](#14-command-line-tool-and-tests) has more on this tool.

**From your own geodata, with the Config Tool.** Your data has to be in EPSG:3035 (GeoJSON gets
converted for you) and shouldn't be in OneDrive, Dropbox or Google Drive, because that corrupts
it. Build the tool once:

```powershell
cd C:\Users\<you>\Documents\GitHub\AugGISConfigTool\AugGISConfigTool
dotnet build AugGISConfigTool.sln -c Release
Get-ChildItem */bin/Release/net10.0/ -Directory
```

The last command should list four folders. Then make the settings file:

```powershell
$C = "C:\Users\<you>\Documents\GitHub\AugGISConfigTool\AugGISConfigTool\AugGISConfigToolConsole\bin\Release\net10.0\AugGISConfigToolConsole.exe"
$W = "C:\Users\<you>\Documents\AugGIS-session"
& $C create_settings -i "C:\path\to\geodata" -o "$W\settings.json"
notepad "$W\settings.json"
```

In `settings.json`, set `"region"` to a single word (like `copenhagen`). For each vector layer, set
`"selectedTypeKey"` to a column that only has a few different values; the default is usually
different for every shape, which gives you one colour per shape. Then:

```powershell
& $C create_config -i "$W\settings.json" -o "$W\config"
```

Your config is now at `$W\config\config.zip`. You'll see `Unsupported GIS file detected` warnings
for files like `.dbf` and `.prj`. You can ignore those. A raster has to cover the whole region,
otherwise the export fails.

## 11. Start the server

```powershell
$Server = "C:\path\to\server-build\AugGISServer.exe"
$Zip = "C:\Users\<you>\Documents\AugGIS-session\windfarms.zip"
$Log = "C:\Users\<you>\Documents\AugGIS-session\server.log"
Start-Process -FilePath $Server -ArgumentList "-batchmode", "-nographics", "-logFile", "`"$Log`"", "`"configUrl=$Zip`"" -WindowStyle Hidden
```

No window opens; the server runs in the background. The `` `" `` bits add quotes around the
paths, so paths with spaces in them still work. (The Config Tool's own `launch_server` leaves
those quotes out, so avoid it if your path has spaces.) The zip path can't contain an `=`.

The first time, Windows asks whether to let the server through the firewall. Allow it on Private
networks.

To check it's running:

```powershell
Get-NetUDPEndpoint -LocalPort 50123
```

If you get a line back, it's listening. After about 20 seconds you can check that the config
loaded:

```powershell
Select-String -Path $Log -Pattern "Loaded config", "Config import completed", "CONFIG WARNING"
```

You want to see `Config import completed!`. Some exceptions about OpenXR near the top of the log
are normal on a server. `Shape data is incorrect skipping shape mesh generation` just means a
polygon was too small to draw.

To stop it:

```powershell
Stop-Process -Name AugGISServer
```

## 12. Join and talk

1. Make sure the voice stack says `ready: True` and the server is running.
2. On the Quest, on the same wifi, open AugGIS, go to Join Session, IP, and enter
   `<laptop IP>:50123`.
3. The voice panel shows up in the world view. The top line tells you whether the voice service
   is reachable. You can move the panel by grabbing the bar underneath it.
4. Pinch Record, say something, and pinch Record again to send it.

Things to try: "hide bathymetry", "show everything", "search for wind farms", "download the first
one", or "hide the wind farms and download the pipelines".

Showing or hiding layers takes 2 to 3 seconds, a search about 6, and a download adds a few seconds
more depending on the layer.

If you want to see what the headsets are sending, run this on the laptop:

```powershell
docker compose -f voice-stack.yml logs interface -f
```

And for the headset's own log, with it plugged in:

```powershell
& $adb logcat -s Unity | Select-String "\[Voice\]"
```

## 13. Day to day

After the first setup, starting up is just:

```powershell
cd C:\Users\<you>\Documents\GitHub\AugGIS\Voice
docker compose -f voice-stack.yml up -d
irm http://localhost:8080/health
```

Then start the server ([section 11](#11-start-the-server)) and join.

A few other situations:

| When | Run |
| --- | --- |
| You pulled changes to `Voice\interface` or `Voice\search` | `docker compose -f voice-stack.yml up -d --build interface search` |
| You edited `Voice\interface\voice-prompt.json` | `docker restart auggis-interface` |
| You edited `.env` | `docker compose -f voice-stack.yml up -d` |
| You're done for the day | `docker compose -f voice-stack.yml down` and `Stop-Process -Name AugGISServer` |

The models stay on disk, so next time nothing gets downloaded again. When you close Docker
Desktop, quit it from the tray icon rather than ending it in Task Manager. Killing it can leave
it unable to start (see [troubleshooting](#15-troubleshooting)).

## 14. Command line tool and tests

`Voice\layers.py` lets you search and download online layers from the terminal. It only needs
Python, no extra packages. From the `Voice` folder:

```powershell
python layers.py search "wind farms"
python layers.py download "wind farms" --pick e1
python layers.py download --name windfarmspoly --zip "C:\Users\<you>\Documents\AugGIS-session\windfarms.zip"
python layers.py download --source geoserver --name northsee:NS_Pipelines
python layers.py download --name windfarmspoly --as-picture
```

| Option | What it does |
| --- | --- |
| `search "words"` | Lists matching layers. Team GeoServer results are numbered `g1, g2...`, EMODnet ones `e1, e2...` |
| `download "words" --pick g2` | Downloads one result from that search. Defaults to `e1` |
| `download --name <name>` | Downloads by the layer's catalogue name (the last column in `search`). Uses EMODnet unless you add `--source geoserver` |
| `--region minx,miny,maxx,maxy` | The area, in EPSG:3035. Defaults to the Belgian coast |
| `--out file.json` | Saves the layer entry (and the image next to it, for picture layers) |
| `--zip file.zip` | Saves a config zip with just this layer |
| `--as-picture` | Gets the layer as an image, the way the map server draws it |

To run the tests (no containers needed), install the packages once from the `Voice` folder:

```powershell
python -m pip install -r interface\requirements.txt -r search\requirements.txt pytest
```

Then:

```powershell
python -m pytest interface
python -m pytest search
```

`Voice\README.md` goes into how downloads, layer groups, images and colours work.

## 15. Troubleshooting

| Problem | What to do |
| --- | --- |
| `external volume "auggis-ollama" not found` | Run `docker volume create auggis-ollama` |
| `could not select device driver "nvidia"` | Docker can't use your graphics card. Update the NVIDIA driver and restart Docker Desktop |
| Health keeps saying `search: preparing the layer list` | The search model isn't downloaded. Run the `ollama pull` command from [section 5](#5-start-the-voice-stack) |
| Health says `whisper: unreachable` | It's still starting. Give it 20 seconds, longer on the very first start |
| `geoserver_login: False` | Fill in the GeoServer lines in `.env`, then `docker compose -f voice-stack.yml up -d` |
| `curl.exe` gives a 400 | Use single quotes around the `-F` values, like in [section 6](#6-test-it-without-a-headset) |
| The panel says `No answer from <address>:8080` | The containers aren't running, port 8080 isn't open, the wifi is set to Public, or the headset is on a different network. Try `http://<laptop IP>:8080/health` in the headset's browser |
| The panel says `search preparing the layer list` | Wait 20 seconds |
| Voice doesn't hear anything | The app doesn't have microphone permission. Reinstall it and say Allow |
| The reply says `BUas refused to start a conversation (User not found)` | Your BUas keys in `.env` are wrong |
| A download says `Nothing from <layer> lies in this region` | That's a real answer: the layer has nothing in the map's area |
| The headset can't join the server | Check the wifi is Private, the server is allowed through the firewall (`Get-NetFirewallRule -DisplayName "*AugGIS*"`), and port 50123 is free (next row) |
| The server log says `Failed to create UDP socket` | Windows has reserved port 50123. Either reserve it for AugGIS (below), or run `$env:MSPXRClientPort = "50300"` before starting the server and join on `:50300` |
| No `Config import completed!` in the log | Check the quotes around the path in [section 11](#11-start-the-server), and that the path has no `=` |
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | Uninstall the old app first ([section 9](#9-install-the-app-on-the-quest)) |
| Docker Desktop shows an error every time it starts | It was force-closed and left files behind. Rename `%LOCALAPPDATA%\Docker\run` to `run.old` and start it again. Don't use Reset to factory defaults |

To reserve port 50123 for AugGIS, run this once as administrator:

```powershell
net stop winnat
netsh int ipv4 add excludedportrange protocol=udp startport=50123 numberofports=1 store=persistent
net start winnat
netsh int ipv4 show excludedportrange protocol=udp
```

50123 should now be in the list with a `*` next to it.

## 16. Where things are

| Path | What's in it |
| --- | --- |
| `Voice/voice-stack.yml` | The four containers. Only `interface` is reachable from outside, on 8080 |
| `Voice/.env.example` | The key names. Copy it to `.env` |
| `Voice/interface/` | The service the headset talks to |
| `Voice/interface/voice-prompt.json` | The language model's instructions and examples |
| `Voice/search/` | The online layer list, search and downloads |
| `Voice/layers.py` | The command line tool |
| `Voice/samples/` | Test recordings |
| `Voice/README.md` | How downloads, groups, images and colours work |
| `Assets/MSP/Scripts/Voice/` | The headset side: recording, sending and the panel |
| `Assets/Settings/Build Profiles/` | `AndroidClientDev` for the Quest, `WindowsServerDev` for the server |
