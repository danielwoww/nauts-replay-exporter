# Guide: Nauts Replay Exporter for everyone

This guide is for people who just want their Awesomenauts highlights as video files: no command line,
no Python, no programming. You download one app, click through a short setup, pick your moments and
press **Export**.

> Nauts Replay Exporter is an unofficial fan-made tool. It uses the game's own "export replay to video"
> feature, just automated. It never touches online play, and the game keeps working normally.

## What you need

* Windows 10 or 11.
* **Awesomenauts** from Steam, the current version (5.0.1a).
* Replays: the game saves them on its own when you play. In-game, look under **Watch > Replays**.
* About 2 GB of free memory (RAM) while exporting.
* Steam can be open or closed. Without it the app uses the game's offline mode.

## 1. Download and install

1. Open the [Releases page](https://github.com/danielwoww/nauts-replay-exporter/releases). Under the newest
   version, download **`Nauts Replay Exporter.exe`**.
2. Double-click the file you downloaded.
   * Windows may show **"Windows protected your PC"**. That happens with every new app that isn't from a
     big publisher. Click **More info**, then **Run anyway**.
3. The app asks whether to install itself:

   ![Install prompt](screenshots/install_prompt.png)

   Click **Yes**. The app gets a **Start-menu** and a **desktop shortcut**, and shows up in Windows
   **Settings > Apps > Installed apps**, where you can uninstall it later. No administrator rights are
   needed. (**No** runs it once without installing.)

## 2. First-time setup

The first time, the app opens a setup window. Work through it from top to bottom:

![Setup, before](screenshots/setup.png)

1. **Find Awesomenauts.** The app looks in your Steam folders by itself. If it shows a red cross, click
   **Browse...** and pick the game folder. To find that folder: in Steam, right-click Awesomenauts and
   choose **Manage > Browse local files**.
2. **Install the exporter into the game.** Close the game first, then click **Install**. This adds one
   small file to the game folder, and the game's own copy of that file is kept next to it. Normal play
   isn't affected: the exporter only does something when this app starts the game for an export.
   **Remove** undoes this.
3. **Video encoder (ffmpeg).** Click **Download ffmpeg**. It's about 100 MB, from gyan.dev, the usual
   ffmpeg download for Windows. With it you get small, good-looking MP4 videos. On an NVIDIA graphics
   card this is also very fast. Without it, the app falls back to the game's own encoder, which makes
   large MPEG files.
   * Already have ffmpeg? Use **Use my ffmpeg.exe...** instead.

When the first three steps have a green check you're done (Steam is optional):

![Setup, done](screenshots/setup_done.png)

You can open this window again at any time with the **Setup...** button at the top right.

## 3. Pick replays (tab "1 Replays")

The first tab lists every replay on your PC, newest first:

![Replays](screenshots/replays.png)

* Click a column header to sort by it.
* Use the **Filter** to narrow the list down. For example, pick your favourite naut under **Character**
  and click **Apply filter**:

  ![Replays with Ayla](screenshots/replays_ayla.png)

* **playable only** hides replays from game versions the exporter can't play (versions older than 4.7.2).
* Select replays (Ctrl-click or Shift-click selects several), then:
  * **Search moments in selected...** finds highlights in them (see step 4), or
  * **Add whole matches of selected replays to moments** exports complete matches.

## 4. Find highlights (tab "2 Moments")

![Moments](screenshots/moments.png)

1. Under **Find**, tick what you're looking for:
   * **multikills**: double, triple, quad … kills.
   * **kills** and **deaths**: every kill or death.
   * **first bloods**, **killing sprees**.
2. **Track player**: leave it empty to follow yourself (the player who recorded the replay), or type
   another player's name.
3. **character**: only moments where that player played this naut (empty = any naut).
4. **pre s / post s**: how many seconds before and after the moment the clip should include.
5. Click **Search**. This is instant and doesn't start the game. Every highlight becomes a row with a
   checkbox. Ticked rows will be exported. To search **one specific match**, select it in tab 1 and choose
   **replays selected in tab 1** (or use **Search moments in selected...** in tab 1).
   * **Check all / Check none** tick or untick everything.
   * Click a row and use **Uncheck highlighted** to skip it.

> **Tip:** hover over any setting to see what it does.

### Close calls

The middle section finds special kills: kills where your last hit was **just enough**, kills you made at
**low HP**, and **skillshot** finishers. These come from the health and damage data
recorded inside the replays, not from the kill feed, so a replay has to be "read" once before it can be
searched.

> **Note:** reading takes about 30 seconds per replay (the game is started in the background to read
> them); a replay is read only once, after that searching it takes no time.

1. Choose which replays: **all filtered replays**, or select one or a few matches in tab 1 and choose
   **replays selected in tab 1**.
2. Tick the kinds you want and click **Find close calls**.
3. Replays that were never read are read now. The game starts in a small window in the corner of your
   screen, behind your other windows (leave it open; it closes by itself), takes about 30 seconds
   per replay and needs no Steam. Every replay is read only once; after that, searching is instant. Start
   with a few replays: reading hundreds takes hours.

Close calls work for replays from game version 5.0 and newer (about 2024 onward), and the rules are made
for Ayla.

## 5. Export (tab "3 Export")

![Export](screenshots/export.png)

The defaults are fine for most people, so you can just click **Export checked clips**. What the settings
do:

| Setting | What it does |
|---|---|
| **Quality** | `nvenc` = fast MP4 on NVIDIA graphics cards (the default when available); `x264-high` = MP4 on any PC; `mpeg-*` = the game's own encoder (big files). The app picks one that works on your PC. |
| **FPS / Resolution** | Frame rate and size of the video, e.g. 60 fps at 1920x1080. |
| **Camera** | `(per clip)` / `follow` = follow the tracked player; `auto` = the game's automatic camera; `overview` = the whole map; `frame` = a still camera that automatically frames you and the players you kill (type a number in **zoom** to always use that size, e.g. `3`); `position` = a fixed spot you choose (x, y, zoom). |
| **Slow motion / speed** | `0.5` = half speed, `0.25` = quarter speed … `2` = double speed. |
| **In-game checkboxes** | What is visible in the video: minimap, chat, top bar, kill messages, bought items, skill bar, and whether music and game sound are recorded. |
| **Output folder** | Where the videos go. Default: **Videos\Nauts Replay Exporter**. |
| **Workers** | How many copies of the game export at the same time (1–3). More is faster but needs about 1.8 GB of RAM each. |
| **Game window** | Pick a size such as `1280x720` to run the game in a small window instead of full screen. **hidden** hides that window completely. |
| **mute game sound** | Keeps your speakers quiet while exporting. **The videos still have their sound.** |
| **Presets** | **Save** your settings under a name and **Load** them later. |

Click **Export checked clips**. The app starts the game, exports every ticked clip and closes the game
again. The game window may appear for a moment; don't click inside it. You can keep using your PC, but
leave the game alone until it's finished. The **Log** shows progress, the **Results** list shows each
finished file, and **Open output folder** takes you to your videos.

Exporting a clip takes roughly as long as the clip itself, plus about 45 seconds to start the game for each
batch. For many batches in a row, tick **use running export server(s)** and click **Start server**. That
keeps the game open between exports so it doesn't have to start each time.

## Troubleshooting

| Problem | What to do |
|---|---|
| "Awesomenauts.exe not found" | Click **Setup...** > **Browse...** and pick the game folder (see step 2). |
| "Close Awesomenauts first" | The exporter can't be installed while the game is running. Quit the game and try again. |
| A clip shows "Connecting to Steam" | Rare. Click **Re-export failed/dialog clips**. If it keeps happening, start Steam first. |
| "No further data for this replay" in the game | You disconnected or crashed in that match and rejoined, so the game saved it as two replays. The exporter repairs this by itself when it exports (the **Log** says "recorded as two replays - merged"). |
| The export stops or a clip fails | Check the **Log**. Click **Re-export failed/dialog clips** to try only those again. |
| No sound in the game while exporting | That's **mute game sound**, which is on purpose. The videos have sound. Your normal game sound comes back automatically. |
| Your antivirus warns about the app | The app includes Frida, the component that reads replays for close calls by looking into the game's memory. Some antivirus programs flag Frida for that reason. The app only uses it on Awesomenauts; you can allow the app, or download the [source](INSTALL.md) instead. |
| Videos are huge `.mpeg` files | ffmpeg isn't set up yet. Open **Setup...** and click **Download ffmpeg**. |
| The game updated and exports stopped working | The exporter is made for game version 5.0.1a. Look for a newer version of this app on the Releases page. |

## Uninstalling

Windows **Settings > Apps > Installed apps**, find **Nauts Replay Exporter**, click **Uninstall**. This
removes the app, its shortcuts and the exporter file from the game folder (the game's own file is put
back). Your replays and exported videos are not touched.

## For the curious

* Everything this app does can also be scripted from the command line: see [USAGE.md](USAGE.md).
  The app has the same commands built in: `"Nauts Replay Exporter.exe" --cli export clips.json -o out`.
* [HOW_IT_WORKS.md](HOW_IT_WORKS.md) explains what happens inside the game.
* The screenshots in this guide use made-up player names
  ([make_demo_game.py](screenshots/make_demo_game.py), [make_screenshots.py](screenshots/make_screenshots.py)).
