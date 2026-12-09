/*
 * nauts_export - headless, command-line replay-to-video exporter for Awesomenauts.
 * Supports game build 423 ("Version 5.0.1a", the current Steam build). See docs/ in the repository.
 *
 * Installed as <game>\xinput1_3.dll; the game's own copy is renamed xinput1_3_orig.dll and every
 * XInput export is forwarded to it. Without the -nautsjob argument the DLL does nothing at all.
 *
 *     Awesomenauts.exe -nautsjob "C:\path\job.txt"        one job, then quit
 *     extra switches: -nautswindow 1280x720 (windowed, Config.txt untouched), -nautshidden (hide the window),
 *                     -nautsnooffline (= "offline 0", also for -nautsserver), -nautsdiag (log menu actions),
 *                     -nautsmute (mute the game's sound output; videos keep their sound),
 *                     -nautscorner (window to the bottom-right corner, behind other windows - full speed,
 *                     unlike -nautshidden while reading replays), -nautsofflinewait <s> (= "offline_wait"), -nautsnoservers (testing: Steam "can't reach" its servers)
 *     Awesomenauts.exe -nautsserver "C:\path\queue"       stay running; process every <queue>\*.job
 *                                                          (oldest name first), then wait for more; a file
 *                                                          named "quit" in the queue stops the game
 *
 * It then drives the game's own replay code directly (no input simulation):
 *   ReplayBrowser::SearchAndWatchReplay(matchId) -> wait for the replay HUD -> select the player to follow
 *   -> ReplayVideoEncoderOptionsApplier::applyOptions(options) -> wait for the video file -> next clip.
 * Progress is logged to <job>.log, results to <job>.result ("done <id> <file>" / "fail <id> <why>").
 * When all clips are processed the game exits.
 *
 * Job file: UTF-8 text, one directive per line, '#' starts a comment.
 *   Defaults (all optional, apply to every following clip):
 *     player YourName            name of the player to follow (camera=follow)
 *     camera follow              follow | auto | auto-red | auto-blue | position | overview (whole map) | frame
 *     position 11 0.7 6          x y width for camera=position (world units; width >= 1.96)
 *     fps 60                     24 | 30 | 60
 *     resolution 1920x1080       any of the in-game resolutions
 *     codec 1                    0/1/2 MPEG1 optimal/high/low, 3/4 x264 high/average, 6 custom
 *     flags 1 1 0 1 0 1 0 1      minimap chat topbar gameplayMessages boughtItems skillDock music sound
 *     encoder -vcodec h264_nvenc ...   replace the x264-high flags (codec 3 -> ffmpeg-gpl, .mp4), e.g. NVENC
 *     offline 0                  keep the "Connecting to Steam" popup (default 1: without a Steam login the DLL
 *                                closes it like the game's "Play offline" button, so it isn't recorded)
 *     offline_wait 20            Steam running but the game not connected at "menu ready": wait this many
 *                                seconds for its servers, then close the popup anyway (default 20)
 *     mute 1                     mute the game window's sound while exporting (the recorded audio is kept)
 *     frame_min 2.4 / frame_max 3.2 / frame_margin 1.1   camera=frame: narrowest / widest automatic width
 *                                (world units; the follow view is 1.96; frame_max 0 = up to the whole map) / room
 *     frame_size 3               camera=frame with a fixed width: only the centre is measured (0 = fit, default)
 *     audio_gain 0.7             level of the recorded sound mix before the limiter (1 = the game's level)
 *     fix_audio 1                fix the game's recorded sound: its mixer wraps around on loud sounds (crackle
 *                                on explosions); soft limiter instead (default on, 0 = the game's own code)
 *     fix_angles 1               fix projectiles that replays draw level when they were aimed downwards (default
 *                                on, 0 = the game's own angles); angle_log 1 logs the decisions, angle_force <id>
 *                                draws that animation template at 90 degrees (to identify it)
 *     realtime 1                 hold the game to real time while recording (one video frame per 1/fps s);
 *                                not needed for the sound (the recorder mixes per frame), kept for testing
 *     clean_start 1              with gameplay messages on: if the replay already played past a clip's start
 *                                (frame measurements, an earlier clip), reload it first - after a jump back,
 *                                messages of the later moments would stay on screen (0 = off)
 *     probe 1                    log camera values for 30 s after a replay loads (for development)
 *   Clips:
 *     clip <id> <replayFolder> <replayID> <startSeconds> <durationSeconds> [key=value ...]
 *       keys: player= camera= x= y= zoom= speed= fps= resolution= codec= flags=10110101 version=412 frame=
 *       camera=frame: a fixed camera fitted around the players in frame=<time>@<name>,... (names %XX-escaped);
 *       before recording the DLL jumps to each time, follows that player and reads where the camera is
 *       version: the replay's Replays.info version; <= 412 switches the chunk reader to 30-bit player ids
 *       speed: playback speed while exporting, e.g. 0.5 = slow motion (0.25 .. 4)
 *       refollow=1: before choosing the player to follow, jump to just before the clip and wait until the replay
 *       is there. For replays merged from two recordings of one match (disconnect + rejoin): the player then
 *       exists twice, and the one chosen at the start of the replay is gone after the gap. camera=frame too.
 *       (player names with spaces: use %20)
 */
#define _CRT_SECURE_NO_WARNINGS
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#define CINTERFACE
#include <windows.h>
#include <mmdeviceapi.h>
#include <audiopolicy.h>
#include <shellapi.h>
#include <math.h>
#include <mmsystem.h>
#pragma comment(lib, "winmm.lib")
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

/* forward every XInput export to the game's original DLL, renamed xinput1_3_orig.dll */
#pragma comment(linker, "/export:XInputGetState=xinput1_3_orig.XInputGetState,@2")
#pragma comment(linker, "/export:XInputSetState=xinput1_3_orig.XInputSetState,@3")
#pragma comment(linker, "/export:XInputGetCapabilities=xinput1_3_orig.XInputGetCapabilities,@4")
#pragma comment(linker, "/export:XInputEnable=xinput1_3_orig.XInputEnable,@5")
#pragma comment(linker, "/export:XInputGetDSoundAudioDeviceGuids=xinput1_3_orig.XInputGetDSoundAudioDeviceGuids,@6")
#pragma comment(linker, "/export:XInputGetBatteryInformation=xinput1_3_orig.XInputGetBatteryInformation,@7")
#pragma comment(linker, "/export:XInputGetKeystroke=xinput1_3_orig.XInputGetKeystroke,@8")
#pragma comment(linker, "/export:XInputGetStateEx=xinput1_3_orig.#100,@100,NONAME")
#pragma comment(linker, "/export:XInputWaitForGuideButton=xinput1_3_orig.#101,@101,NONAME")
#pragma comment(linker, "/export:XInputCancelGuideButtonWait=xinput1_3_orig.#102,@102,NONAME")
#pragma comment(linker, "/export:XInputPowerOffController=xinput1_3_orig.#103,@103,NONAME")

#define IMAGE_BASE 0x400000u
static uintptr_t g_base;
#define VA(x) (g_base + ((uintptr_t)(x) - IMAGE_BASE))   /* the exe is ASLR-relocated */

/* ---------------------------------------------------------------- game addresses (build 423) */
enum {
    A_FRAME_UPDATE        = 0x94fe80, /* game-thread per-frame update, called from the 0x950fd0 loop */
    A_HUD_BUILD           = 0x7e4fc0, /* replay HUD setup (thiscall, ecx = HUD)                     */
    A_SEARCH_AND_WATCH    = 0x5610b0, /* ReplayBrowser::searchAndWatch(std::string id, bool online)  */
    A_RELOAD_FROM_DISK    = 0x55e720, /* ReplaysFromDiskContainer::reloadReplaysFromDisk (xmm1 arg)   */
    A_SELECT_PLAYER       = 0x80d7f0, /* ReplayToolbar::selectPlayer(slot) - the 1..6 hotkeys        */
    A_APPLY_OPTIONS       = 0x813d60, /* ReplayVideoEncoderOptionsApplier::applyOptions(options)     */
    A_ENCODING_DONE_POPUP = 0x814850, /* shows "Video recording finished. Go to video?" (ret 4)      */
    A_STRING_ASSIGN       = 0x4517a0, /* std::string::assign(const char *)                           */
    A_SAVEGAME_SAVE       = 0xa9eb80, /* SaveGameManager::save (fastcall, no args) - disabled in export mode */
    A_MENU_SINGLETON      = 0x10878e4,/* global menu manager; +0xec = replay browser                 */
    A_RELOAD_FLOAT        = 0xf7498c, /* float constant the game passes in xmm1 to the reload        */
    A_X264_HIGH_FLAGS_PUSH= 0x815df7, /* "push <x264 high flags string>" in codec->flags (FUN_00815d90) */
    A_X264_HIGH_FLAGS     = 0xf30330, /* "-vcodec libx264 -preset veryfast -y -crf 15 -pix_fmt yuv420p" */
    A_SET_PLAYBACK_SPEED  = 0x8099a0, /* ReplayTimeControlDock::setPlaybackSpeed (ecx = dock, xmm1 = speed) */
    A_ID_WIDTH_MOV        = 0x7d98f0, /* mov dword [esi+0x38], 0x40 - player-id bit width in replay chunks */
    A_REPLAY_FORMAT       = 0x1087980,/* global: ReplayFormatSettings* (+0x38 = player-id width), lazily created */
    A_SWITCH_TO_OFFLINE   = 0x60bc40, /* menu action Switch_To_Offline (0x0e) = the "Play offline" button      */
    A_NETWORK_MANAGER     = 0x1087c68,/* global: network manager singleton used by that action               */
    A_STEAM_MANAGER       = 0x10879e0,/* global: SteamManager*, +8 = SteamAPI_Init() succeeded               */
};
struct Expect { uintptr_t va; unsigned char bytes[8]; int n; };
static const struct Expect EXPECT[] = {      /* refuse to touch anything that isn't build 423 */
    { A_FRAME_UPDATE,        {0x55,0x8b,0xec,0x6a,0xff,0x68}, 6 },
    { A_HUD_BUILD,           {0x55,0x8b,0xec,0x6a,0xff,0x68}, 6 },
    { A_SELECT_PLAYER,       {0x55,0x8b,0xec}, 3 },
    { A_APPLY_OPTIONS,       {0x55,0x8b,0xec}, 3 },
    { A_SEARCH_AND_WATCH,    {0x55,0x8b,0xec}, 3 },
    { A_ENCODING_DONE_POPUP, {0x55,0x8b,0xec,0x6a,0xff,0x68}, 6 },
    { A_SAVEGAME_SAVE,       {0x55,0x8b,0xec,0x6a,0xff,0x68}, 6 },
    { A_SWITCH_TO_OFFLINE,   {0x55,0x8b,0xec,0x6a,0xff,0x68}, 6 },
};

/* MSVC 2015+ std::string (x86): 16-byte small-string buffer, size, capacity */
typedef struct { union { char buf[16]; char *ptr; } u; unsigned size, cap; } StdString;
static const char *ss_cstr(const StdString *s) { return s->cap >= 16 ? s->u.ptr : s->u.buf; }
static void ss_init(StdString *s) { memset(s, 0, sizeof *s); s->cap = 15; }
static void ss_set_short(StdString *s, const char *v) {      /* only for strings < 16 chars */
    ss_init(s); strncpy(s->u.buf, v, 15); s->size = (unsigned)strlen(s->u.buf);
}

/* the export dock's options, as built by FUN_00810a50 from its widgets */
typedef struct {
    StdString fps;            /* +0x00 "60 fps"                                         */
    StdString resolution;     /* +0x18 "1920x1080"                                      */
    int   camera;             /* +0x30 0 auto, 1 auto red, 2 auto blue, 3 current character, 4 current position */
    int   startType;          /* +0x34 0 beginning, 1 current time, 2 specific time     */
    float startMin, startSec; /* +0x38 +0x3c                                            */
    int   endType;            /* +0x40 0 end, 1 duration, 2 specific time               */
    float durMin, durSec;     /* +0x44 +0x48                                            */
    int   codec;              /* +0x4c                                                  */
    unsigned char flags[8];   /* +0x50 minimap chat topbar msgs items skillDock music sound */
} ExportOptions;
typedef char static_assert_options_size[sizeof(ExportOptions) == 0x58 ? 1 : -1];

/* __thiscall == __fastcall with an unused edx (C has no __thiscall function pointers) */
typedef void (__fastcall *ApplyOptions_t)(void *applier, void *edx, ExportOptions *opts);
typedef void (__fastcall *SelectPlayer_t)(void *toolbar, void *edx, int slot);
typedef void (__fastcall *SearchAndWatch_t)(void *browser, void *edx, StdString matchId, int online); /* ret 0x1c */
typedef void (__fastcall *StringAssign_t)(StdString *s, void *edx, const char *text);

/* ---------------------------------------------------------------- job */
enum { CAM_AUTO = 0, CAM_AUTO_RED = 1, CAM_AUTO_BLUE = 2, CAM_FOLLOW = 3, CAM_POSITION = 4, CAM_OVERVIEW = 5 /* position, fitted to the map */,
       CAM_FRAME = 6 /* position, fitted around the players in frame= */ };
#define MAX_FRAME_POINTS 12
typedef struct {
    char id[32], folder[64], replayId[32];
    double start, dur;
    wchar_t player[64];
    int camera, codec, version, refollow;
    float x, y, zoom, speed;
    char fps[16], res[16];
    unsigned char flags[8];
    int nframe;                                   /* camera=frame: (time, player) points to keep in view */
    float frameT[MAX_FRAME_POINTS];
    wchar_t frameWho[MAX_FRAME_POINTS][48];
} Clip;
static float g_frameMin = 2.4f, g_frameMargin = 1.1f;   /* frame_min / frame_margin directives */
static float g_frameSize;                                 /* frame_size: fixed width for camera=frame (0 = fit) */
static float g_frameMax = 3.2f;                           /* frame_max: widest automatic frame (0 = no limit) */
static float g_audioGain = 0.7f;                         /* audio_gain: level of the recorded mix (the game's is hot) */
static int   g_fixAudio = 1;                              /* fix_audio 0: the game's own (wrapping) sound conversion */
static int   g_fixAngles = 1;                             /* fix_angles 0: the game's own (level) projectile angles */
static int   g_angleLog;                                  /* angle_log 1: log the projectile-angle decisions */
static int   g_angleForce = -1;                           /* angle_force <template>: draw it at 90 degrees (testing) */
static char  g_dumpAudio[MAX_PATH];                       /* diagnostic "dumpaudio <folder>": raw pipe writes */
static int   g_realtime = 0;                              /* realtime 1: pace frames while recording */
static int   g_cleanStart = 1;                            /* clean_start: reload rather than seek back (messages) */
static float g_furthest;                                  /* furthest replay time played since the replay loaded */
static Clip  *g_clips;
static int    g_nclips, g_cur;
static Clip   g_def;                         /* defaults for following clips */
static char   g_jobPath[MAX_PATH], g_logPath[MAX_PATH], g_resPath[MAX_PATH], g_encDir[MAX_PATH];
static int    g_probe;
static int    g_offline = 1;                 /* close the connection popup when Steam isn't available ("offline 0" = off) */
static int    g_offlineWait = 20;            /* seconds to wait for the game's servers when Steam is running */
static int    g_mute;                        /* -nautsmute / "mute 1": mute the game's sound output */
static int    g_muted;                       /* the mute currently applied (0/1) */
static BOOL   g_noNet;                       /* -nautsnoservers: pretend Steam never reached its servers (testing) */
static int    g_winW, g_winH;                /* -nautswindow WxH: windowed instead of the Config.txt mode */
static BOOL   g_hidden;                      /* -nautshidden: hide the game window (rendering continues) */
static char   g_encoderFlags[512];           /* "encoder <flags>": replaces the x264-high flags (codec 3) */
static char   g_serverDir[MAX_PATH];         /* -nautsserver <dir>: keep running, take *.job files from dir */
static BOOL   g_jobActive;

static void xlog(const char *fmt, ...) {
    FILE *f = fopen(g_logPath, "a");
    if (!f) return;
    SYSTEMTIME t; GetLocalTime(&t);
    fprintf(f, "%02d:%02d:%02d.%03d ", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds);
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}
static void result(const char *fmt, ...) {
    FILE *f = fopen(g_resPath, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static int parse_camera(const char *v) {
    if (!_stricmp(v, "auto")) return CAM_AUTO;
    if (!_stricmp(v, "auto-red")) return CAM_AUTO_RED;
    if (!_stricmp(v, "auto-blue")) return CAM_AUTO_BLUE;
    if (!_stricmp(v, "position")) return CAM_POSITION;
    if (!_stricmp(v, "overview")) return CAM_OVERVIEW;
    if (!_stricmp(v, "frame")) return CAM_FRAME;
    return CAM_FOLLOW;
}
static int hexval(char ch) { return ch >= '0' && ch <= '9' ? ch - '0' : ch >= 'a' && ch <= 'f' ? ch - 'a' + 10 : ch >= 'A' && ch <= 'F' ? ch - 'A' + 10 : -1; }
static void url_name(const char *v, size_t n, wchar_t *out, int outLen) {   /* %XX (e.g. %20 = space) -> UTF-8 -> wide */
    char tmp[192]; size_t k = 0;
    for (size_t i = 0; i < n && v[i] && k < sizeof tmp - 1; i++) {
        if (v[i] == '%' && i + 2 < n && hexval(v[i + 1]) >= 0 && hexval(v[i + 2]) >= 0) {
            tmp[k++] = (char)(hexval(v[i + 1]) * 16 + hexval(v[i + 2])); i += 2;
        } else tmp[k++] = v[i];
    }
    tmp[k] = 0;
    MultiByteToWideChar(CP_UTF8, 0, tmp, -1, out, outLen);
}
static void set_player(Clip *c, const char *v) { url_name(v, strlen(v), c->player, 64); }
static void set_frame(Clip *c, const char *v) {           /* "661.5@Name,661.5@Other%20Name" */
    c->nframe = 0;
    while (*v && c->nframe < MAX_FRAME_POINTS) {
        const char *at = strchr(v, '@'), *comma = strchr(v, ',');
        if (!at || (comma && comma < at)) break;
        if (!comma) comma = v + strlen(v);
        c->frameT[c->nframe] = (float)atof(v);
        url_name(at + 1, (size_t)(comma - at - 1), c->frameWho[c->nframe], 48);
        c->nframe++;
        v = *comma ? comma + 1 : comma;
    }
}
static void set_flags(Clip *c, const char *v) {           /* "1 1 0 1 0 1 0 1" or "11010101" */
    int i = 0;
    for (const char *p = v; *p && i < 8; p++) if (*p == '0' || *p == '1') c->flags[i++] = (unsigned char)(*p == '1');
}
static void apply_setting(Clip *c, const char *key, const char *v) {
    if (!strcmp(key, "player")) set_player(c, v);
    else if (!strcmp(key, "camera")) c->camera = parse_camera(v);
    else if (!strcmp(key, "x")) c->x = (float)atof(v);
    else if (!strcmp(key, "y")) c->y = (float)atof(v);
    else if (!strcmp(key, "zoom")) c->zoom = (float)atof(v);
    else if (!strcmp(key, "fps")) snprintf(c->fps, sizeof c->fps, "%d fps", atoi(v));
    else if (!strcmp(key, "resolution")) snprintf(c->res, sizeof c->res, "%s", v);
    else if (!strcmp(key, "codec")) c->codec = atoi(v);
    else if (!strcmp(key, "speed")) c->speed = (float)atof(v);
    else if (!strcmp(key, "version")) c->version = atoi(v);
    else if (!strcmp(key, "refollow")) c->refollow = atoi(v);
    else if (!strcmp(key, "flags")) set_flags(c, v);
    else if (!strcmp(key, "frame")) set_frame(c, v);
    else if (!strcmp(key, "frame_min")) g_frameMin = (float)atof(v);
    else if (!strcmp(key, "frame_margin")) g_frameMargin = (float)atof(v);
    else if (!strcmp(key, "frame_size")) g_frameSize = (float)atof(v);
    else if (!strcmp(key, "frame_max")) g_frameMax = (float)atof(v);
    else if (!strcmp(key, "clean_start")) g_cleanStart = atoi(v);
    else if (!strcmp(key, "realtime")) g_realtime = atoi(v);
    else if (!strcmp(key, "dumpaudio")) snprintf(g_dumpAudio, MAX_PATH, "%s", v);
    else if (!strcmp(key, "fix_audio")) g_fixAudio = atoi(v);
    else if (!strcmp(key, "fix_angles")) g_fixAngles = atoi(v);
    else if (!strcmp(key, "angle_log")) g_angleLog = atoi(v);
    else if (!strcmp(key, "angle_force")) g_angleForce = atoi(v);
    else if (!strcmp(key, "audio_gain")) g_audioGain = (float)atof(v);
}

static BOOL load_job(void) {
    FILE *f = fopen(g_jobPath, "r");
    if (!f) return FALSE;
    if (!g_clips) g_clips = (Clip *)calloc(8192, sizeof(Clip));
    g_nclips = g_cur = 0; g_probe = 0; g_encoderFlags[0] = 0; g_frameMin = 2.4f; g_frameMargin = 1.1f; g_frameMax = 3.2f; g_frameSize = 0; g_cleanStart = 1; g_realtime = 0;
    memset(&g_def, 0, sizeof g_def);
    g_def.camera = CAM_FOLLOW; g_def.codec = 1; g_def.zoom = 1.96f; g_def.speed = 1.0f;
    strcpy(g_def.fps, "60 fps"); strcpy(g_def.res, "1920x1080");
    set_flags(&g_def, "11010101");
    char line[1024];
    while (fgets(line, sizeof line, f)) {
        char *p = line; while (*p == ' ' || *p == '\t') p++;
        p[strcspn(p, "\r\n")] = 0;
        if (*p == '#' || !*p) continue;
        char key[32] = "";
        sscanf(p, "%31s", key);
        char *rest = p + strlen(key); while (*rest == ' ') rest++;
        if (!strcmp(key, "probe")) g_probe = atoi(rest);
        else if (!strcmp(key, "offline")) g_offline = atoi(rest);
        else if (!strcmp(key, "offline_wait")) g_offlineWait = atoi(rest);
        else if (!strcmp(key, "mute")) g_mute = atoi(rest);
        else if (!strcmp(key, "encoder")) snprintf(g_encoderFlags, sizeof g_encoderFlags, "%s", rest);
        else if (!strcmp(key, "position")) sscanf(rest, "%f %f %f", &g_def.x, &g_def.y, &g_def.zoom);
        else if (!strcmp(key, "clip") && g_nclips < 8192) {
            Clip *c = &g_clips[g_nclips];
            *c = g_def;
            int used = 0;
            if (sscanf(rest, "%31s %63s %31s %lf %lf%n", c->id, c->folder, c->replayId, &c->start, &c->dur, &used) < 5) continue;
            for (char *tok = strtok(rest + used, " \t"); tok; tok = strtok(NULL, " \t")) {
                char *eq = strchr(tok, '=');
                if (eq) { *eq = 0; apply_setting(c, tok, eq + 1); }
            }
            g_nclips++;
        } else apply_setting(&g_def, key, rest);
    }
    fclose(f);
    return g_nclips > 0;
}

/* ---------------------------------------------------------------- hooking */
static void *g_frameTramp, *g_hudTramp;
static void * volatile g_hud;            /* set on the loader thread when a replay HUD is built */

static void *hook5(uintptr_t target, void *detour) {
    unsigned char *t = (unsigned char *)VirtualAlloc(NULL, 32, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    memcpy(t, (void *)target, 5);                       /* push ebp; mov ebp,esp; push -1 */
    t[5] = 0xE9; *(int *)(t + 6) = (int)((target + 5) - (uintptr_t)(t + 10));
    DWORD old; VirtualProtect((void *)target, 5, PAGE_EXECUTE_READWRITE, &old);
    *(unsigned char *)target = 0xE9;
    *(int *)(target + 1) = (int)((uintptr_t)detour - (target + 5));
    VirtualProtect((void *)target, 5, old, &old);
    FlushInstructionCache(GetCurrentProcess(), (void *)target, 5);
    return t;
}
static void patch_bytes(uintptr_t target, const void *bytes, int n) {
    DWORD old; VirtualProtect((void *)target, n, PAGE_EXECUTE_READWRITE, &old);
    memcpy((void *)target, bytes, n);
    VirtualProtect((void *)target, n, old, &old);
    FlushInstructionCache(GetCurrentProcess(), (void *)target, n);
}

/* hook with n stolen bytes (whole, position-independent instructions) */
static void *hookN(uintptr_t target, int n, void *detour) {
    unsigned char *t = (unsigned char *)VirtualAlloc(NULL, 32, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    memcpy(t, (void *)target, n);
    t[n] = 0xE9; *(int *)(t + n + 1) = (int)((target + n) - (uintptr_t)(t + n + 5));
    unsigned char j[16]; memset(j, 0x90, sizeof j);
    j[0] = 0xE9; *(int *)(j + 1) = (int)((uintptr_t)detour - (target + 5));
    patch_bytes(target, j, n);
    return t;
}

static void on_frame(void);
/* 0x94fe80 receives a float in xmm1 (non-standard), so save the SSE registers too */
__declspec(naked) static void frame_detour(void) {
    __asm {
        pushad
        pushfd
        sub esp, 128
        movdqu [esp], xmm0
        movdqu [esp+16], xmm1
        movdqu [esp+32], xmm2
        movdqu [esp+48], xmm3
        movdqu [esp+64], xmm4
        movdqu [esp+80], xmm5
        movdqu [esp+96], xmm6
        movdqu [esp+112], xmm7
        call on_frame
        movdqu xmm0, [esp]
        movdqu xmm1, [esp+16]
        movdqu xmm2, [esp+32]
        movdqu xmm3, [esp+48]
        movdqu xmm4, [esp+64]
        movdqu xmm5, [esp+80]
        movdqu xmm6, [esp+96]
        movdqu xmm7, [esp+112]
        add esp, 128
        popfd
        popad
        jmp [g_frameTramp]
    }
}
__declspec(naked) static void hud_detour(void) {
    __asm {
        mov g_hud, ecx
        jmp [g_hudTramp]
    }
}

/* allow several game instances (one per parallel export worker): the game refuses to start when the
   named mutex "Awesomenauts" already exists (FUN_008630a0) */
static HANDLE WINAPI fake_OpenMutexW(DWORD access, BOOL inherit, LPCWSTR name) {
    if (name && !wcscmp(name, L"Awesomenauts")) return NULL;
    return OpenMutexW(access, inherit, name);
}

/* -nautswindow / -nautshidden: the game creates its window with SDL 1.2's SDL_SetVideoMode(w, h, bpp, flags)
   using Config.txt values; change them on the way in so Config.txt itself is never touched. The replay encoder
   renders off-screen at the export resolution, so the window size doesn't affect the videos. */
#define SDL_FULLSCREEN_FLAG 0x80000000u
#define SDL_NOFRAME_FLAG    0x00000020u
static void *(__cdecl *g_realSetVideoMode)(int, int, int, unsigned);
static void hide_game_window(void);
static void *__cdecl fake_SetVideoMode(int w, int h, int bpp, unsigned flags) {
    if (g_winW > 0 && g_winH > 0) {
        xlog("SDL_SetVideoMode %dx%d flags %08X -> windowed %dx%d", w, h, flags, g_winW, g_winH);
        w = g_winW; h = g_winH;
        flags &= ~(SDL_FULLSCREEN_FLAG | SDL_NOFRAME_FLAG);
    }
    void *surface = g_realSetVideoMode(w, h, bpp, flags);
    hide_game_window();                                   /* hidden right away, not at the first frame */
    return surface;
}
static BOOL g_offscreen;                     /* -nautscorner: small window in the screen corner, behind other windows */
static void hide_game_window(void) {
    static BOOL done;
    if (done || !(g_hidden || g_offscreen)) return;
    DWORD pid = GetCurrentProcessId();
    for (HWND h = FindWindowW(NULL, NULL); h; h = GetWindow(h, GW_HWNDNEXT)) {
        DWORD wp; GetWindowThreadProcessId(h, &wp);
        if (wp == pid && IsWindowVisible(h) && !GetWindow(h, GW_OWNER)) {
            if (g_offscreen) {   /* stays on screen: a hidden or off-screen window makes the game ~7x slower */
                RECT wr, work; GetWindowRect(h, &wr);
                SystemParametersInfoW(SPI_GETWORKAREA, 0, &work, 0);
                SetWindowPos(h, HWND_BOTTOM, work.right - (wr.right - wr.left), work.bottom - (wr.bottom - wr.top), 0, 0,
                             SWP_NOSIZE | SWP_NOACTIVATE);
                xlog("game window moved to the corner, behind other windows");
            } else {
                ShowWindow(h, SW_HIDE);                  /* off the screen and the taskbar */
                xlog("game window hidden");
            }
            done = TRUE;
        }
    }
}

/* keep the game believing it has focus, so it keeps updating in the background */
static int __cdecl fake_GetAppState(void) { return 7; /* SDL_APPMOUSEFOCUS|SDL_APPINPUTFOCUS|SDL_APPACTIVE */ }

static void *patch_iat(const char *dll, const char *fn, void *replacement) {
    IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)g_base;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(g_base + dos->e_lfanew);
    IMAGE_DATA_DIRECTORY dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    for (IMAGE_IMPORT_DESCRIPTOR *d = (IMAGE_IMPORT_DESCRIPTOR *)(g_base + dir.VirtualAddress); d->Name; d++) {
        if (_stricmp((char *)(g_base + d->Name), dll)) continue;
        IMAGE_THUNK_DATA *names = (IMAGE_THUNK_DATA *)(g_base + d->OriginalFirstThunk);
        IMAGE_THUNK_DATA *iat = (IMAGE_THUNK_DATA *)(g_base + d->FirstThunk);
        for (; names->u1.AddressOfData; names++, iat++) {
            if (names->u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
            IMAGE_IMPORT_BY_NAME *ibn = (IMAGE_IMPORT_BY_NAME *)(g_base + names->u1.AddressOfData);
            if (strcmp((char *)ibn->Name, fn)) continue;
            DWORD old; VirtualProtect(&iat->u1.Function, 4, PAGE_READWRITE, &old);
            void *orig = (void *)(uintptr_t)iat->u1.Function;
            iat->u1.Function = (DWORD)(uintptr_t)replacement;
            VirtualProtect(&iat->u1.Function, 4, old, &old);
            xlog("patched %s!%s", dll, fn);
            return orig;
        }
    }
    xlog("WARNING: import %s!%s not found", dll, fn);
    return NULL;
}

/* ---------------------------------------------------------------- game helpers */
static void *rd(void *p, int off) { return p ? *(void **)((char *)p + off) : NULL; }

static void *browser(void) { return rd(*(void **)VA(A_MENU_SINGLETON), 0xec); }
static void *toolbar(void) { return rd(g_hud, 0x5c); }
static void *dock(void)    { return rd(g_hud, 0x54); }
static char *director(void){ return (char *)rd(dock(), 0xc); }   /* camera director (applier[1]) */
static float *camera(void) { return (float *)rd(director(), 0x28); }

/* camera boundaries of the current map (the free camera is clamped to them), see FUN_00788850 */
static BOOL map_bounds(float *left, float *right, float *top, float *bottom) {
    char *dir = director();
    char *settings = (char *)rd(rd(rd(rd(dir, 0x14), 0x1c), 0x30), 0x34);
    char *mode = (char *)rd(dir, 8);
    if (!settings || !mode) return FALSE;
    int arena = mode[0xc2] ? 4 : 0;
    *left = *(float *)(settings + 0x214 + arena);  *right = *(float *)(settings + 0x21c + arena);
    *top = *(float *)(settings + 0x224 + arena);   *bottom = *(float *)(settings + 0x22c + arena);
    return TRUE;
}

static void reload_replays_from_disk(void *b) {
    void *container = rd(b, 0x64);
    uintptr_t fn = VA(A_RELOAD_FROM_DISK), fconst = VA(A_RELOAD_FLOAT);
    if (!container) return;
    __asm {
        mov eax, fconst
        movss xmm1, dword ptr [eax]
        mov ecx, container
        call fn
    }
}

/* "encoder <flags>": point the x264-high flags push (codec 3, ffmpeg-gpl, .mp4) at our own string */
static void apply_encoder_flags(void) {
    static char buf[512];
    uintptr_t imm = VA(A_X264_HIGH_FLAGS_PUSH) + 1, target = VA(A_X264_HIGH_FLAGS);
    if (g_encoderFlags[0]) { strcpy(buf, g_encoderFlags); target = (uintptr_t)buf; }
    if (*(uintptr_t *)imm != target) {
        patch_bytes(imm, &target, 4);
        xlog(g_encoderFlags[0] ? "encoder flags for codec 3: %s" : "encoder flags for codec 3 restored%s", g_encoderFlags);
    }
}

/* ReplayTimeControlDock::setPlaybackSpeed - the encoder renders at the replay's playback speed */
static void set_playback_speed(void *timeDock, float speed) {
    uintptr_t fn = VA(A_SET_PLAYBACK_SPEED);
    if (!timeDock) return;
    __asm {
        movss xmm1, speed
        mov ecx, timeDock
        call fn
    }
}

/* Replay time controls (ReplayTimeControlDock = applier[3]): the rewind/forward buttons (0x8096c0) just write
   the wanted time in seconds to *(dock+8)+0x34; the play/pause button calls setPaused (0x8098f0,
   thiscall(bool), ret 4), which stores the state in dock+0x10 (1 = paused). */
#define A_SET_PAUSED 0x8098f0
typedef void (__fastcall *SetPaused_t)(void *timeDock, void *edx, int paused);
static void *time_dock(void) { return rd(dock(), 0x14); }
static float *replay_clock(void) { return (float *)((char *)rd(time_dock(), 8) + 0x34); }
static void set_paused(int on) { if (time_dock()) ((SetPaused_t)VA(A_SET_PAUSED))(time_dock(), NULL, on); }

/* The match ID shown in the game is the replayID in base 30 (no look-alike letters), most significant
   digit first, followed by the alphabet's first character - see FUN_004ef490. */
static void match_id_from_replay_id(const char *replayId, char *out) {
    static const char A[] = "0123456789BCFGHJKLMNPQRSTVWXYZ";
    unsigned long long n = _strtoui64(replayId, NULL, 10);
    char tmp[32]; int k = 0;
    do { tmp[k++] = A[n % 30]; n /= 30; } while (n);
    for (int i = 0; i < k; i++) out[i] = tmp[k - 1 - i];
    out[k] = A[0]; out[k + 1] = 0;
}

/* Replays recorded by build 412 (4.7.2) store player ids in 30 bits; build 423 reads 64. Everything else in
   the chunk format is identical and the game still ships the 412 data files (Data\Versions\*_412.dat), so
   setting the width before loading the replay is all it takes. The setting is global and only re-applied
   when the format version changes, so set it for every replay. */
static void set_player_id_width(int replayVersion) {
    unsigned char width = (replayVersion && replayVersion <= 412) ? 30 : 64;
    uintptr_t imm = VA(A_ID_WIDTH_MOV) + 3;
    if (*(unsigned char *)imm != width) patch_bytes(imm, &width, 1);
    char *settings = *(char **)VA(A_REPLAY_FORMAT);
    if (settings) *(int *)(settings + 0x38) = width;
    xlog("player-id width %d (replay version %d)", width, replayVersion);
}

/* ---------------------------------------------------------------- connection popup (exports without Steam)
   Without a Steam login (Steam not running, offline, or the back-end unreachable) the menus show an
   "Establishing connection... Connecting to Steam" popup on top of everything, and the replay encoder records
   it into every clip. The popup belongs to the "main" menu and stays while the menu-script variable
   main.connectingAtStart is true. The game's own "Play offline" button (enabled only when Network.hasUserId)
   ends up running the main menu's handler  if (main.connectingAtStart) { on "skip": Assign_Variable
   main.connectingAtStart = false }  - the DLL runs that same Assign_Variable entry itself.

   Menu scripts are trees of nodes: +0x18 id, +0x1c parent, children at +0x20/+0x24 (12-byte elements, the
   node pointer at +8). Action entries (vtable 0xf201c4) hold the action type at +0x38 and the action object
   at +0x3c; entry method 0x6da7b0 = execute(ctx, instance) (thiscall, ret 8). The ctx/instance belong to the
   running menu instance, so the DLL learns them by watching which entries of each tree execute. */
#define A_ENTRY_EXECUTE   0x6da7b0          /* menu action entry: execute(ctx, instance)          */
#define VT_ENTRY          0xf201c4          /* action entry                                          */
#define ACT_ASSIGN        1                 /* Assign_Variable                                       */
static BOOL steam_initialised(void) {
    char *mgr = *(char **)VA(A_STEAM_MANAGER);
    return mgr && mgr[8];
}
static BOOL g_diag;                          /* -nautsdiag: log menu action entries as they execute */
static void *g_entryTramp;
static struct { void *root, *ctx, *inst, *entry; } g_roots[128];
static volatile LONG g_nroots;
static int g_diagSeen[0x10000];
static BOOL readable(const void *p, size_t n) {
    MEMORY_BASIC_INFORMATION mi;
    if ((uintptr_t)p < 0x10000 || !VirtualQuery(p, &mi, sizeof mi) || mi.State != MEM_COMMIT) return FALSE;
    if (mi.Protect & (PAGE_NOACCESS | PAGE_GUARD)) return FALSE;
    return (uintptr_t)p + n <= (uintptr_t)mi.BaseAddress + mi.RegionSize;
}
static void __stdcall on_entry(unsigned char *entry, void *ctx, void *inst, void *ret) {
    unsigned char *root = entry;
    for (int i = 0; i < 64 && *(void **)(root + 0x1c); i++) root = *(unsigned char **)(root + 0x1c);  /* tree root */
    int n = g_nroots, k;
    for (k = 0; k < n && g_roots[k].root != root; k++) ;
    if (k == n && n < 128) { g_roots[n].root = root; g_nroots = n + 1; }
    if (k < 128) { g_roots[k].ctx = ctx; g_roots[k].inst = inst; g_roots[k].entry = entry; }
    if (g_diag) {
        unsigned id = *(unsigned *)(entry + 0x18) & 0xffff;
        if (g_diagSeen[id]++ < 3)
            xlog("diag entry %p id %#x type %#x obj %p parent %p ctx %p inst %p from %08X", entry, *(unsigned *)(entry + 0x18),
                 *(unsigned *)(entry + 0x38), *(void **)(entry + 0x3c), *(void **)(entry + 0x1c), ctx, inst,
                 (unsigned)((uintptr_t)ret - g_base + IMAGE_BASE));
    }
}
__declspec(naked) static void entry_detour(void) {
    __asm {
        pushad
        push [esp + 32]        /* return address */
        push [esp + 32 + 12]   /* instance */
        push [esp + 32 + 12]   /* ctx */
        push ecx               /* entry */
        call on_entry
        popad
        jmp [g_entryTramp]
    }
}
static BOOL std_string_is(const unsigned char *p, const char *text) {   /* MSVC std::string */
    if (!readable(p, 24)) return FALSE;
    unsigned size = *(unsigned *)(p + 16), cap = *(unsigned *)(p + 20);
    if (size != strlen(text)) return FALSE;
    const char *d = cap >= 16 ? *(const char **)p : (const char *)p;
    return readable(d, size) && !memcmp(d, text, size);
}
static BOOL is_connecting_assign(unsigned char *node) {   /* Assign_Variable main.connectingAtStart = false */
    unsigned char *act = *(unsigned char **)(node + 0x3c);
    if (*(unsigned *)(node + 0x38) != ACT_ASSIGN || !readable(act, 0x80) || !std_string_is(act + 0xc, "main.connectingAtStart"))
        return FALSE;
    for (int off = 0x24; off <= 0x68; off += 4)
        if (std_string_is(act + off, "false")) return TRUE;
    return FALSE;
}
/* Event handlers aren't in the trees' child lists, so look for the entry among the action entries allocated
   next to an entry of the same tree that has executed (entries come from the same pool). */
static unsigned char *find_connecting_assign(void *root, unsigned char *sample) {
    MEMORY_BASIC_INFORMATION mi;
    uintptr_t vt = VA(VT_ENTRY);
    if (!sample || !VirtualQuery(sample, &mi, sizeof mi) || mi.State != MEM_COMMIT) return NULL;
    unsigned char *b = (unsigned char *)mi.BaseAddress, *e = b + mi.RegionSize - 0x40;
    for (unsigned char *p = b; p < e; p += 4) {
        if (*(uintptr_t *)p != vt || !is_connecting_assign(p)) continue;
        unsigned char *r = p;
        for (int i = 0; i < 64 && r && readable(r + 0x1c, 4); i++) {
            if (!*(void **)(r + 0x1c)) break;
            r = *(unsigned char **)(r + 0x1c);
        }
        if (r == root) return p;
    }
    return NULL;
}
/* close the connection popup like "Play offline" does; TRUE when done (or not possible) */
static BOOL close_connection_popup(void) {
    for (int k = 0; k < g_nroots; k++) {
        unsigned char *entry = find_connecting_assign(g_roots[k].root, (unsigned char *)g_roots[k].entry);
        if (!entry) continue;
        void *ctx = g_roots[k].ctx, *inst = g_roots[k].inst;
        uintptr_t fn = VA(A_ENTRY_EXECUTE);
        xlog("connection popup: running main.connectingAtStart = false (entry %p, ctx %p, instance %p)", entry, ctx, inst);
        __asm { push inst
                push ctx
                mov ecx, entry
                call fn }
        return TRUE;
    }
    return FALSE;
}

/* The "Network" menu variables (struct = *(menu manager + 0xe0), recomputed every frame by 0x60c980):
   +0x14 isConnectedToCloud. 1 = connected, 0 = not (yet), -1 = unknown. */
static int net_connected(void) {
    char *mm = *(char **)VA(A_MENU_SINGLETON);
    unsigned char *nv = mm && readable(mm + 0xe0, 4) ? *(unsigned char **)(mm + 0xe0) : NULL;
    if (!nv || !readable(nv, 0x30)) return -1;
    return nv[0x14] != 0;
}

/* -nautsnoservers (testing): Steam's "servers connected" callback (id 101, 0x5273a0: mov byte [ecx+0x2c], 1)
   stores 0 instead, as if Steam couldn't reach its servers. (Failing the game's own sockets doesn't do it:
   the game connects through the Steam client.) */
#define A_SERVERS_CONNECTED_CB 0x5273a0
#define A_LOGGED_ON_AT_START   0x527138       /* mov eax, 1 after SteamUser()->BLoggedOn(): +0x2c at start-up */

/* ---------------------------------------------------------------- mute (-nautsmute / "mute 1")
   Mutes this process's audio session on every playback device (the per-app switch in the Windows volume
   mixer). The game renders the video's sound itself and pipes it to ffmpeg, so the recording keeps it.
   Windows remembers per-app volume, so the DLL unmutes again when it exits; a marker file covers crashes
   and killed instances: the next start of the game (exporting or not) unmutes it. */
static const GUID MY_CLSID_MMDeviceEnumerator = {0xBCDE0395, 0xE52F, 0x467C, {0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E}};
static const GUID MY_IID_IMMDeviceEnumerator = {0xA95664D2, 0x9614, 0x4F35, {0xA7, 0x46, 0xDE, 0x8D, 0xB6, 0x36, 0x17, 0xE6}};
static const GUID MY_IID_IAudioSessionManager = {0xBFA971F1, 0x4D5E, 0x40BB, {0x93, 0x5E, 0x96, 0x70, 0x39, 0xBF, 0xBE, 0xE4}};
static char g_muteFlag[MAX_PATH];
static void mute_flag_path(void) {
    char base[MAX_PATH];
    if (!GetEnvironmentVariableA("LOCALAPPDATA", base, MAX_PATH)) { g_muteFlag[0] = 0; return; }
    snprintf(g_muteFlag, MAX_PATH, "%s\\nautsexport", base);
    CreateDirectoryA(g_muteFlag, NULL);
    snprintf(g_muteFlag, MAX_PATH, "%s\\nautsexport\\muted_%lu.flag", base, GetCurrentProcessId());
}
static int set_session_mute(BOOL on) {        /* returns the number of devices changed */
    HRESULT hi = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    IMMDeviceEnumerator *en = NULL; IMMDeviceCollection *col = NULL; UINT n = 0; int changed = 0;
    if (SUCCEEDED(CoCreateInstance(&MY_CLSID_MMDeviceEnumerator, NULL, CLSCTX_ALL, &MY_IID_IMMDeviceEnumerator, (void **)&en))
        && SUCCEEDED(IMMDeviceEnumerator_EnumAudioEndpoints(en, eRender, DEVICE_STATE_ACTIVE, &col))
        && SUCCEEDED(IMMDeviceCollection_GetCount(col, &n))) {
        for (UINT i = 0; i < n; i++) {
            IMMDevice *dev = NULL; IAudioSessionManager *sm = NULL; ISimpleAudioVolume *vol = NULL;
            if (SUCCEEDED(IMMDeviceCollection_Item(col, i, &dev))
                && SUCCEEDED(IMMDevice_Activate(dev, &MY_IID_IAudioSessionManager, CLSCTX_ALL, NULL, (void **)&sm))
                && SUCCEEDED(IAudioSessionManager_GetSimpleAudioVolume(sm, NULL, FALSE, &vol))
                && SUCCEEDED(ISimpleAudioVolume_SetMute(vol, on, NULL))) changed++;
            if (vol) ISimpleAudioVolume_Release(vol);
            if (sm) IAudioSessionManager_Release(sm);
            if (dev) IMMDevice_Release(dev);
        }
    }
    if (col) IMMDeviceCollection_Release(col);
    if (en) IMMDeviceEnumerator_Release(en);
    if (SUCCEEDED(hi)) CoUninitialize();
    return changed;
}
static DWORD WINAPI mute_thread(LPVOID on) {  /* COM on its own thread: never disturbs the game's apartment */
    int n = set_session_mute((BOOL)(uintptr_t)on);
    if (g_logPath[0]) xlog("sound output %s on %d playback device(s)", on ? "muted" : "unmuted", n);
    return 0;
}
static void apply_mute(BOOL wait) {
    if (g_mute == g_muted) return;
    g_muted = g_mute;
    if (!g_muteFlag[0]) mute_flag_path();
    if (g_muteFlag[0]) {
        if (g_muted) { FILE *f = fopen(g_muteFlag, "w"); if (f) fclose(f); }
        else DeleteFileA(g_muteFlag);
    }
    HANDLE t = CreateThread(NULL, 0, mute_thread, (LPVOID)(uintptr_t)g_muted, 0, NULL);
    if (t) { if (wait) WaitForSingleObject(t, 3000); CloseHandle(t); }
}
/* a previous instance that muted and then crashed or was killed: unmute (runs in every game start) */
static DWORD WINAPI unmute_leftovers(LPVOID unused) {
    (void)unused;
    char base[MAX_PATH], pat[MAX_PATH], path[MAX_PATH]; WIN32_FIND_DATAA fd; BOOL any = FALSE;
    if (!GetEnvironmentVariableA("LOCALAPPDATA", base, MAX_PATH)) return 0;
    snprintf(pat, MAX_PATH, "%s\\nautsexport\\muted_*.flag", base);
    HANDLE h = FindFirstFileA(pat, &fd);
    if (h == INVALID_HANDLE_VALUE) return 0;
    do {
        DWORD pid = strtoul(fd.cFileName + 6, NULL, 10);
        HANDLE p = OpenProcess(SYNCHRONIZE, FALSE, pid);
        BOOL alive = p && WaitForSingleObject(p, 0) == WAIT_TIMEOUT;
        if (p) CloseHandle(p);
        if (alive || pid == GetCurrentProcessId()) continue;          /* still exporting (or this instance) */
        snprintf(path, MAX_PATH, "%s\\nautsexport\\%s", base, fd.cFileName);
        DeleteFileA(path); any = TRUE;
    } while (FindNextFileA(h, &fd));
    FindClose(h);
    if (any && !g_mute) {
        set_session_mute(FALSE);
        Sleep(20000);                           /* again once the game's sound is running */
        if (!g_mute) set_session_mute(FALSE);
    }
    return 0;
}

static BOOL search_and_watch(const char *replayId) {
    void *b = browser();
    if (!b) return FALSE;
    char matchId[40]; match_id_from_replay_id(replayId, matchId);
    StdString s; ss_init(&s);
    ((StringAssign_t)VA(A_STRING_ASSIGN))(&s, NULL, matchId);   /* game-allocated; the callee frees it */
    xlog("SearchAndWatchReplay(%s = replayID %s)", ss_cstr(&s), replayId);
    ((SearchAndWatch_t)VA(A_SEARCH_AND_WATCH))(b, NULL, s, 0);  /* 0 = look the ID up on disk */
    return TRUE;
}

static const wchar_t *wstr_at(void *p) {     /* MSVC std::wstring: 8-wchar small-string buffer */
    unsigned cap = *(unsigned *)((char *)p + 20);
    return cap >= 8 ? *(const wchar_t **)p : (const wchar_t *)p;
}

/* slot of the player whose top-bar portrait shows `name`, or -1; logs all names when asked */
static int find_player_slot(const wchar_t *name, BOOL logNames) {
    void *tb = toolbar();
    if (!tb) return -1;
    void **begin = (void **)rd(tb, 100), **end = (void **)rd(tb, 0x68);
    if (!begin || end < begin) return -1;
    int n = (int)(end - begin), found = -1;
    for (int i = 0; i < n && i < 16; i++) {
        void *info = rd(begin[i], 0x1c);
        if (!info) continue;
        const wchar_t *pn = wstr_at((char *)info + 0x68);
        if (!pn[0] && rd(info, 0x4c))                     /* some replays leave +0x68 empty: second copy */
            pn = wstr_at((char *)rd(info, 0x4c) + 0xc0);
        if (logNames) xlog("  slot %d: %ls", i, pn);
        if (found < 0 && !_wcsicmp(pn, name)) found = i;
    }
    return found;
}

static void start_export(const Clip *c) {
    void *d = dock();
    ExportOptions o; memset(&o, 0, sizeof o);
    ss_set_short(&o.fps, c->fps);
    ss_set_short(&o.resolution, c->res);
    o.camera = c->camera;
    o.startType = 2; o.startMin = (float)((int)c->start / 60); o.startSec = (float)(c->start - 60 * ((int)c->start / 60));
    o.endType = 1;   o.durMin = (float)((int)c->dur / 60);     o.durSec = (float)(c->dur - 60 * ((int)c->dur / 60));
    o.codec = c->codec;
    memcpy(o.flags, c->flags, 8);
    float savedZoom = 0;
    if ((c->camera == CAM_POSITION || c->camera == CAM_OVERVIEW) && camera()) {
        /* Free ("current position") camera. Measured: the visible width in world units equals the camera
           zoom (height = width * 9/16), the game halves the value it takes from director+0x30, and the view
           is clamped inside the map's camera boundaries. */
        float x = c->x, y = c->y, width = c->zoom, l, r, t, b;
        if (map_bounds(&l, &r, &t, &b)) {
            result("info %s bounds %.3f %.3f %.3f %.3f", c->id, l, r, t, b);
            if (c->camera == CAM_OVERVIEW) {
                float w = r - l, h = t - b, aspect = 16.0f / 9.0f;
                x = (l + r) / 2; y = (t + b) / 2;
                width = w > h * aspect ? w : h * aspect;
            }
        }
        o.camera = CAM_POSITION;
        savedZoom = *(float *)(director() + 0x30);
        *(float *)(director() + 0x30) = 2 * width;
        camera()[1] = x;
        camera()[2] = y;
        xlog("camera position x %.2f y %.2f width %.2f", x, y, width);
    }
    /* the dock's button handler builds this 5-pointer "applier" from its own fields */
    void *applier[5] = { rd(d, 4), rd(d, 0xc), rd(d, 8), rd(d, 0x14), rd(d, 0x10) };
    xlog("applyOptions clip %s: start %.0f:%04.1f dur %.0f:%04.1f camera %d fps '%s' res '%s' codec %d",
         c->id, o.startMin, o.startSec, o.durMin, o.durSec, o.camera, c->fps, c->res, c->codec);
    ((ApplyOptions_t)VA(A_APPLY_OPTIONS))(applier, NULL, &o);
    if (savedZoom) *(float *)(director() + 0x30) = savedZoom;
    if (c->speed > 0 && c->speed != 1.0f) {           /* applyOptions resets the speed to 1x */
        set_playback_speed(applier[3], c->speed);
        xlog("playback speed %.3f", c->speed);
    }
}

/* newest finished encoder output for a replay folder */
static void newest_output(const char *folder, char *out, FILETIME *when) {
    char pat[MAX_PATH]; snprintf(pat, sizeof pat, "%s\\%s_*", g_encDir, folder);
    WIN32_FIND_DATAA fd; HANDLE h = FindFirstFileA(pat, &fd);
    out[0] = 0; when->dwHighDateTime = when->dwLowDateTime = 0;
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (strstr(fd.cFileName, "-temp")) continue;
        if (CompareFileTime(&fd.ftLastWriteTime, when) > 0) { *when = fd.ftLastWriteTime; strcpy(out, fd.cFileName); }
    } while (FindNextFileA(h, &fd));
    FindClose(h);
}
static BOOL temp_files_exist(const char *folder) {
    char pat[MAX_PATH]; snprintf(pat, sizeof pat, "%s\\%s_*-temp*", g_encDir, folder);
    WIN32_FIND_DATAA fd; HANDLE h = FindFirstFileA(pat, &fd);
    if (h == INVALID_HANDLE_VALUE) return FALSE;
    FindClose(h); return TRUE;
}

/* ---------------------------------------------------------------- job state machine (game thread) */
enum { S_WAIT_MENU, S_OFFLINE_WAIT, S_OFFLINE, S_LOAD, S_WAIT_HUD, S_SETTLE, S_FOLLOW, S_FRAME, S_EXPORT, S_WAIT_ENC, S_NEXT, S_DONE, S_QUIT, S_IDLE, S_OFFLINE_SETTLE, S_REFOLLOW };
static int g_refollowed = -1;                            /* clip index whose refollow jump is done */
static int   g_state = S_WAIT_MENU;
static DWORD g_t0, g_frames, g_lastBeat, g_menuSeen, g_encFrames0;
static int   g_retried;
static char  g_loadedFolder[64];
static FILETIME g_prevTime;

static void enter(int s) { g_state = s; g_t0 = GetTickCount(); }
static DWORD elapsed(void) { return GetTickCount() - g_t0; }

static void fail_clip(const char *why) {
    xlog("clip %s FAILED: %s", g_clips[g_cur].id, why);
    result("fail %s %s", g_clips[g_cur].id, why);
    g_cur++;
    enter(S_NEXT);
}

/* camera=frame. For each (time, player) point: jump the replay to that time (paused), let the camera follow
   that player and read where it settles - the follow camera centres on the player, so camera x/y is the
   player's position in the same coordinates the fixed camera uses, give or take: it trails the player (0.35
   sideways, 0.25 down, 0.5 up - jumps) and it stops half a view from the map edges (a reading at that limit
   reaches to the edge). Frame all those areas (points > 1.6 units from the median left out):
   width = margin * max(box width, box height * 16/9) kept within frame_min..frame_max (and the map);
   frame_size fixes the width. When the area doesn't fit, centre on the average of the points instead of the
   box. Defaults: frame_min 2.4, frame_max 3.2 (the follow view is 1.96), margin 1.1. */
static int g_fk, g_fphase, g_fn;
static float g_fx0, g_fx1, g_fy0, g_fy1, g_px[MAX_FRAME_POINTS], g_py[MAX_FRAME_POINTS], g_pe[MAX_FRAME_POINTS][4];  /* l r b t reach */
static int cmp_float(const void *a, const void *b) { float d = *(const float *)a - *(const float *)b; return d < 0 ? -1 : d > 0; }
/* box of the measured points; points more than 1.6 units from the median (a fall, a teleport) are left out
   when most points remain */
static void frame_box(void) {
    float sx[MAX_FRAME_POINTS], sy[MAX_FRAME_POINTS];
    memcpy(sx, g_px, sizeof sx); memcpy(sy, g_py, sizeof sy);
    qsort(sx, g_fn, sizeof(float), cmp_float); qsort(sy, g_fn, sizeof(float), cmp_float);
    float mx = sx[g_fn / 2], my = sy[g_fn / 2];
    int keep = 0;
    for (int i = 0; i < g_fn; i++) keep += fabsf(g_px[i] - mx) <= 1.6f && fabsf(g_py[i] - my) <= 1.6f;
    BOOL filter = keep * 2 > g_fn;
    int first = 1;
    for (int i = 0; i < g_fn; i++) {
        if (filter && !(fabsf(g_px[i] - mx) <= 1.6f && fabsf(g_py[i] - my) <= 1.6f)) {
            xlog("frame: point %.2f %.2f is far from the others - left out", g_px[i], g_py[i]);
            continue;
        }
        float x0 = g_pe[i][0], x1 = g_pe[i][1], y0 = g_pe[i][2], y1 = g_pe[i][3];
        if (first) { g_fx0 = x0; g_fx1 = x1; g_fy0 = y0; g_fy1 = y1; first = 0; }
        if (x0 < g_fx0) g_fx0 = x0;
        if (x1 > g_fx1) g_fx1 = x1;
        if (y0 < g_fy0) g_fy0 = y0;
        if (y1 > g_fy1) g_fy1 = y1;
    }

}
static void frame_finish(Clip *c) {
    if (!g_fn) {
        xlog("frame: no player position found - following %ls instead", c->player);
        c->camera = CAM_FOLLOW;
        int slot = c->player[0] ? find_player_slot(c->player, FALSE) : -1;
        if (slot >= 0) ((SelectPlayer_t)VA(A_SELECT_PLAYER))(toolbar(), NULL, slot);
        enter(S_EXPORT);
        return;
    }
    frame_box();
    float aspect = 16.0f / 9.0f, w = g_fx1 - g_fx0, h = g_fy1 - g_fy0;
    float fit = g_frameMargin * (w > h * aspect ? w : h * aspect), width = fit, l, r, t, b;
    if (width < g_frameMin) width = g_frameMin;
    if (g_frameMax > 0 && width > g_frameMax) width = g_frameMax;
    if (g_frameSize > 0) width = g_frameSize;          /* frame_size: only the centre is measured */
    c->x = (g_fx0 + g_fx1) / 2; c->y = (g_fy0 + g_fy1) / 2;
    if (width < fit) {                                 /* doesn't fit: centre on where most of it happens */
        float sx = 0, sy = 0; int n = 0;
        for (int i = 0; i < g_fn; i++) {
            float px = (g_pe[i][0] + g_pe[i][1]) / 2, py = (g_pe[i][2] + g_pe[i][3]) / 2;
            if (px < g_fx0 || px > g_fx1 || py < g_fy0 || py > g_fy1) continue;   /* left-out outlier */
            sx += px; sy += py; n++;
        }
        if (n) { c->x = sx / n; c->y = sy / n; }
    }
    if (map_bounds(&l, &r, &t, &b)) {
        float mw = r - l, mh = t - b, full = mw > mh * aspect ? mw : mh * aspect;
        if (width > full) width = full;
    }
    c->zoom = width;
    c->camera = CAM_POSITION;
    xlog("frame: %d points, box x %.2f..%.2f y %.2f..%.2f -> centre %.2f %.2f width %.2f", g_fn, g_fx0, g_fx1, g_fy0, g_fy1,
         c->x, c->y, c->zoom);
    result("info %s frame %.3f %.3f %.3f", c->id, c->x, c->y, c->zoom);
    enter(S_EXPORT);
}
static void frame_step(Clip *c) {
    float *cam = camera();
    if (!cam || !time_dock()) { g_fn = 0; frame_finish(c); return; }
    if (*(unsigned char *)((char *)time_dock() + 0x10)) set_paused(0);     /* keep it playing */
    if (g_fk >= c->nframe) { frame_finish(c); return; }
    if (g_fphase == 0) {                             /* jump + follow this point's player */
        int slot = find_player_slot(c->frameWho[g_fk], FALSE);
        if (slot < 0) { xlog("frame: %ls not in this replay - skipped", c->frameWho[g_fk]); g_fk++; return; }
        float t = c->frameT[g_fk] - 1.0f;             /* jump 1 s early: the camera settles while it plays on */
        *replay_clock() = t > 0 ? t : 0;
        ((SelectPlayer_t)VA(A_SELECT_PLAYER))(toolbar(), NULL, slot);
        g_fphase = 1; g_t0 = GetTickCount();
        return;
    }
    /* read when the replay reaches the point's time (or give up waiting after 4 s) */
    if (elapsed() < 500 || (*replay_clock() < c->frameT[g_fk] && elapsed() < 4000)) return;
    float x = cam[1], y = cam[2];
    xlog("frame: t %.1f %ls at x %.2f y %.2f (clock %.2f)", c->frameT[g_fk], c->frameWho[g_fk], x, y, *replay_clock());
    g_px[g_fn] = x; g_py[g_fn] = y;
    {   /* Where the player can be, given this camera reading: the follow camera trails the player (more while
           jumping), and it stops at the map edges - a reading at that limit means the player is somewhere
           between it and the edge. */
        float *e = g_pe[g_fn], l, r, t, b, hw = cam[8] / 2, hh = cam[8] * 9.0f / 32.0f;
        e[0] = x - 0.35f; e[1] = x + 0.35f; e[2] = y - 0.25f; e[3] = y + 0.5f;
        if (map_bounds(&l, &r, &t, &b)) {
            if (x <= l + hw + 0.02f) e[0] = l;
            if (x >= r - hw - 0.02f) e[1] = r;
            if (y <= b + hh + 0.02f) e[2] = b;
            if (y >= t - hh - 0.02f) e[3] = t;
        }
    }
    if (*replay_clock() > g_furthest) g_furthest = *replay_clock();
    g_fn++; g_fk++; g_fphase = 0;
}

static void probe_camera(void) {
    static DWORD last;
    char *dir = director(); float *cam = camera();
    if (!dir || !cam || GetTickCount() - last < 2000) return;
    last = GetTickCount();
    float l = 0, r = 0, t = 0, b = 0; map_bounds(&l, &r, &t, &b);
    xlog("probe mode %d zoomDefault %.2f | cam x %.2f y %.2f zoom %.2f [3]%.3f [7]%.2f | bounds L %.2f R %.2f T %.2f B %.2f",
         *(int *)(dir + 0x40), *(float *)(dir + 0x30), cam[1], cam[2], cam[8], cam[3], cam[7], l, r, t, b);
}

/* server mode: take the oldest *.job file from the queue folder */
static BOOL take_next_job(void) {
    char pat[MAX_PATH], best[MAX_PATH] = "", quit[MAX_PATH];
    snprintf(quit, MAX_PATH, "%s\\quit", g_serverDir);
    if (GetFileAttributesA(quit) != INVALID_FILE_ATTRIBUTES) { DeleteFileA(quit); enter(S_QUIT); return FALSE; }
    snprintf(pat, MAX_PATH, "%s\\*.job", g_serverDir);
    WIN32_FIND_DATAA fd; HANDLE h = FindFirstFileA(pat, &fd);
    if (h == INVALID_HANDLE_VALUE) return FALSE;
    do { if (!best[0] || strcmp(fd.cFileName, best) < 0) strcpy(best, fd.cFileName); } while (FindNextFileA(h, &fd));
    FindClose(h);
    snprintf(g_jobPath, MAX_PATH, "%s\\%s", g_serverDir, best);
    snprintf(g_logPath, MAX_PATH, "%s.log", g_jobPath);
    snprintf(g_resPath, MAX_PATH, "%s.result", g_jobPath);
    DeleteFileA(g_resPath);
    if (!load_job()) {
        result("error empty-job");
        char done[MAX_PATH]; snprintf(done, MAX_PATH, "%s.done", g_jobPath); MoveFileExA(g_jobPath, done, MOVEFILE_REPLACE_EXISTING);
        return FALSE;
    }
    xlog("server: job %s with %d clips", best, g_nclips);
    apply_encoder_flags();
    g_jobActive = TRUE;
    return TRUE;
}

static void server_log_path(void) { snprintf(g_logPath, MAX_PATH, "%s\\server.log", g_serverDir); }

/* While recording, hold the game to real time: the encoder gives every video frame exactly 1/fps of game time,
   but the sound it records comes from the game's mixer, which runs on the real clock. When the game renders
   faster (windowed/hidden, no vsync) or slower than real time, pieces of sound get skipped or repeated -
   choppy audio. Experimental: "realtime 1" turns it on (not proven to help yet). */
static void pace_frame(int fps) {
    static LARGE_INTEGER freq, next;
    static int lastFps;
    LARGE_INTEGER now;
    if (!freq.QuadPart) { QueryPerformanceFrequency(&freq); timeBeginPeriod(1); }
    QueryPerformanceCounter(&now);
    LONGLONG step = freq.QuadPart / (fps > 0 ? fps : 60);
    if (fps != lastFps || now.QuadPart - next.QuadPart > freq.QuadPart / 4) next.QuadPart = now.QuadPart;  /* (re)start */
    lastFps = fps;
    next.QuadPart += step;
    for (;;) {
        QueryPerformanceCounter(&now);
        LONGLONG left = next.QuadPart - now.QuadPart;
        if (left <= 0) break;
        if (left > freq.QuadPart / 500) Sleep(1);               /* > 2 ms left: sleep, then spin the rest */
    }
}

/* Video frames reach the encoder's ffmpeg as raw BGRA through WriteFile (several MB each); pacing those writes
   paces the recording (the encoder renders several frames per game-loop pass, so the frame hook can't). */
static BOOL (WINAPI *g_realWriteFile)(HANDLE, LPCVOID, DWORD, LPDWORD, LPOVERLAPPED);
static volatile LONG g_videoWrites;
/* Recording mixer fix. The replay recorder mixes its sound in floating point and then converts each sample with
   cvttss2si + a 16-bit store (0x70a4f0) - no clamping, so anything louder than full scale wraps around to the
   opposite extreme (+33742 becomes -31794): harsh crackling on explosions and other loud sounds, also in the
   game's own export. The DLL replaces that loop with a stereo peak limiter on the float values (instant gain
   reduction to stay under full scale, ~50 ms recovery) instead of wrapping ("fix_audio 0" = the game's loop). */
#define A_PCM_LOOP      0x70a4f0          /* cvttss2si ecx,[ebx+edx*4]; mov [edi+edx*2],cx; inc edx; cmp edx,esi; jl */
#define A_PCM_LOOP_END  0x70a4fe
static volatile LONG g_audioPeaks;           /* sample pairs that were beyond full scale (limited) */
static float g_limGain = 1.0f;               /* limiter gain, carried across buffers */
static volatile LONG g_audioClamped;         /* samples that still hit full scale (should stay ~0) */
/* Stereo limiter: the gain follows the needed reduction smoothly (~0.5 ms down, ~80 ms back up) so loud
   moments get quieter instead of distorted; a hard clamp only catches what slips through while it reacts. */
static void __cdecl convert_samples(const float *src, short *dst, int n) {
    const float ceiling = 30000.0f, attack = 0.045f, release = 1.0f / (0.08f * 44100.0f);
    float g = g_limGain, pre = g_audioGain;
    if (g_dumpAudio[0]) {                        /* diagnostic: the mixer's float samples before conversion */
        char path[MAX_PATH]; snprintf(path, MAX_PATH, "%s/mix_float.raw", g_dumpAudio);
        FILE *f = fopen(path, "ab"); if (f) { fwrite(src, sizeof(float), n, f); fclose(f); }
    }
    for (int i = 0; i + 1 < n; i += 2) {
        float l = src[i] * pre, r = src[i + 1] * pre, pk = l < 0 ? -l : l, pr = r < 0 ? -r : r;
        if (pr > pk) pk = pr;
        float want = pk > ceiling ? ceiling / pk : 1.0f;
        if (want < g) { g += (want - g) * attack; if (pk > ceiling) g_audioPeaks++; }
        else g += (1.0f - g) * release;
        l *= g; r *= g;
        if (l > 32767.0f || l < -32768.0f || r > 32767.0f || r < -32768.0f) g_audioClamped++;
        dst[i] = (short)(l > 32767.0f ? 32767 : l < -32768.0f ? -32768 : l);
        dst[i + 1] = (short)(r > 32767.0f ? 32767 : r < -32768.0f ? -32768 : r);
    }
    if (n & 1) dst[n - 1] = (short)(src[n - 1] * pre * g);
    g_limGain = g;
}
/* Broken sounds. In replays of older game versions (4.7.2 / 412) some sound sources render garbage - random
   floats up to 1e38 and NaN, in bursts of 2-12 samples (~11% of a clip) - which turns into a loud noise wall.
   0x709810 adds the per-sound float buffers (vector of 0x20-byte entries: +0 float *stereo, +8 frames) into the
   mix; before it runs, every buffer with impossible values is silenced for that frame. */
#define A_MIX_SOURCES   0x709810          /* thiscall(ecx = vector<entry>*, edx = frames) -> float *mix */
static void *g_mixTramp;
static volatile LONG g_badSoundFrames;
static void __stdcall sanitize_sources(unsigned char **vec) {
    if (!vec || !vec[0]) return;
    for (unsigned char *e = vec[0]; e + 0x20 <= vec[1]; e += 0x20) {
        float *buf = *(float **)e; int frames = *(int *)(e + 8);
        if (!buf || frames <= 0) continue;
        for (int i = 0; i < frames * 2; i++) {
            float v = buf[i];
            if (v != v || v > 200000.0f || v < -200000.0f) {          /* NaN, inf or absurd */
                memset(buf, 0, frames * 2 * sizeof(float));
                g_badSoundFrames++;
                break;
            }
        }
    }
}
__declspec(naked) static void mix_sources_detour(void) {
    __asm {
        pushad
        push ecx
        call sanitize_sources
        popad
        jmp [g_mixTramp]
    }
}
static uintptr_t g_pcmLoopEnd;
__declspec(naked) static void pcm_loop_detour(void) {
    __asm {
        pushad
        push esi                /* count */
        push edi                /* 16-bit output */
        push ebx                /* float input */
        call convert_samples
        add esp, 12
        popad
        mov edx, esi            /* as if the loop ran to the end */
        jmp [g_pcmLoopEnd]
    }
}
static void patch_pcm_loop(void) {
    static const unsigned char expect[] = {0xF3, 0x0F, 0x2C, 0x0C, 0x93, 0x66, 0x89, 0x0C, 0x57, 0x42, 0x3B, 0xD6, 0x7C, 0xF2};
    if (memcmp((void *)VA(A_PCM_LOOP), expect, sizeof expect)) { xlog("unexpected code at the recording mixer - sound not fixed"); return; }
    g_pcmLoopEnd = VA(A_PCM_LOOP_END);
    unsigned char jmp[14]; memset(jmp, 0x90, sizeof jmp);
    jmp[0] = 0xE9; *(int *)(jmp + 1) = (int)((uintptr_t)pcm_loop_detour - (VA(A_PCM_LOOP) + 5));
    patch_bytes(VA(A_PCM_LOOP), jmp, sizeof jmp);
    xlog("recording mixer: peak limiter instead of 16-bit wrap-around");
    static const unsigned char mixPrologue[] = {0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x0C};
    if (!memcmp((void *)VA(A_MIX_SOURCES), mixPrologue, 6)) {
        g_mixTramp = hookN(VA(A_MIX_SOURCES), 6, (void *)mix_sources_detour);
        xlog("recording mixer: broken sounds are silenced");
    } else xlog("unexpected code at the recording mixer sum - broken sounds not filtered");
}

static BOOL WINAPI paced_WriteFile(HANDLE h, LPCVOID buf, DWORD n, LPDWORD written, LPOVERLAPPED ov) {
    BOOL audio = g_state == S_WAIT_ENC && n < 640 * 360 * 4 && n >= 256 && (n & 3) == 0 && GetFileType(h) == FILE_TYPE_PIPE;
    if (audio && g_dumpAudio[0]) {
        char path[MAX_PATH]; snprintf(path, MAX_PATH, "%s/pipe_%p.raw", g_dumpAudio, h);
        FILE *f = fopen(path, "ab"); if (f) { fwrite(buf, 1, n, f); fclose(f); }
    }
    if (n >= 640 * 360 * 4 && g_state == S_WAIT_ENC && g_clips) {
        InterlockedIncrement(&g_videoWrites);
        if (g_realtime) pace_frame(atoi(g_clips[g_cur].fps));
    }
    return g_realWriteFile(h, buf, n, written, ov);
}

/* The game's encoder starts ffmpeg (a console program) with CreateProcessA, which pops up a console window
   for every clip; in export mode those run without one. */
static BOOL (WINAPI *g_realCreateProcessA)(LPCSTR, LPSTR, LPSECURITY_ATTRIBUTES, LPSECURITY_ATTRIBUTES, BOOL, DWORD, LPVOID,
                                           LPCSTR, LPSTARTUPINFOA, LPPROCESS_INFORMATION);
static BOOL WINAPI quiet_CreateProcessA(LPCSTR app, LPSTR cmd, LPSECURITY_ATTRIBUTES pa, LPSECURITY_ATTRIBUTES ta, BOOL inherit,
                                        DWORD flags, LPVOID env, LPCSTR dir, LPSTARTUPINFOA si, LPPROCESS_INFORMATION pi) {
    flags |= CREATE_NO_WINDOW;
    if (si) { si->dwFlags |= STARTF_USESHOWWINDOW; si->wShowWindow = SW_HIDE; }
    return g_realCreateProcessA(app, cmd, pa, ta, inherit, flags, env, dir, si, pi);
}

static void on_frame(void) {
    g_frames++;
    hide_game_window();

    if (GetTickCount() - g_lastBeat > (g_state <= S_WAIT_HUD ? 3000u : 30000u)) {
        g_lastBeat = GetTickCount();
        unsigned char *net = (unsigned char *)rd(rd(rd(*(void **)VA(A_NETWORK_MANAGER), 8), 0x24), 0x84);
        xlog("beat: frame %lu state %d clip %d/%d | net +2c %d +2d %d +40 %d", g_frames, g_state, g_cur, g_nclips,
             net ? net[0x2c] : -1, net ? net[0x2d] : -1, net ? *(int *)(net + 0x40) : -1);
    }
    switch (g_state) {
    case S_WAIT_MENU: {
        void *b = browser();
        if (b && !g_menuSeen) { g_menuSeen = GetTickCount(); xlog("menu objects exist - waiting for the menu to settle"); }
        if (g_menuSeen && GetTickCount() - g_menuSeen > 12000) {
            xlog("menu ready");
            xlog("Steam %s, game servers %s", steam_initialised() ? "initialised" : "not available (SteamAPI_Init failed)",
                 net_connected() == 1 ? "connected" : net_connected() == 0 ? "not connected" : "unknown");
            apply_mute(FALSE);
            if (g_offline && g_entryTramp) {
                if (!steam_initialised()) { enter(S_OFFLINE); break; }
                if (net_connected() != 1) {
                    xlog("Steam is running but the game isn't connected to its servers - waiting up to %d s", g_offlineWait);
                    enter(S_OFFLINE_WAIT); break;
                }
            }
            reload_replays_from_disk(b);
            enter(g_serverDir[0] ? S_IDLE : S_LOAD);
        } else if (elapsed() > 300000) { xlog("menu never became ready"); result("error menu-timeout"); enter(S_QUIT); }
        break;
    }
    case S_OFFLINE_WAIT:                             /* Steam is up: give the game's servers some time */
        if (net_connected() == 1) {
            xlog("game servers connected after %lu s", elapsed() / 1000);
            reload_replays_from_disk(browser());
            enter(g_serverDir[0] ? S_IDLE : S_LOAD);
        } else if (elapsed() > (DWORD)g_offlineWait * 1000) {
            xlog("game servers didn't answer within %d s - closing the connection popup (offline mode)", g_offlineWait);
            enter(S_OFFLINE);
        }
        break;
    case S_OFFLINE:                                  /* close the "Connecting to Steam" popup */
        if (close_connection_popup()) { enter(S_OFFLINE_SETTLE); break; }
        if (elapsed() > 15000) {
            xlog("connection popup: main.connectingAtStart assignment not found (%ld menu trees)", g_nroots);
            for (int k = 0; k < g_nroots; k++) {
                unsigned char *r = (unsigned char *)g_roots[k].root;
                xlog("  tree %p vt %08X id %#x children %d", r, (unsigned)(*(uintptr_t *)r - g_base + IMAGE_BASE),
                     *(unsigned *)(r + 0x18), (int)((*(char **)(r + 0x24) - *(char **)(r + 0x20)) / 12));
            }
            enter(S_OFFLINE_SETTLE);
        }
        break;
    case S_OFFLINE_SETTLE:
        if (elapsed() < 3000) break;                 /* the main menu fades in */
        reload_replays_from_disk(browser());
        enter(g_serverDir[0] ? S_IDLE : S_LOAD);
        break;
    case S_LOAD:
        if (elapsed() < 1500) break;                     /* let the disk reload settle */
        g_hud = NULL; g_furthest = 0; g_refollowed = -1;
        set_player_id_width(g_clips[g_cur].version);
        if (!search_and_watch(g_clips[g_cur].replayId)) { fail_clip("no replay browser"); break; }
        strcpy(g_loadedFolder, g_clips[g_cur].folder);
        g_retried = 0;
        enter(S_WAIT_HUD);
        break;
    case S_WAIT_HUD: {
        if (g_hud && toolbar() && dock()) { xlog("replay loaded"); enter(S_SETTLE); break; }
        unsigned char *b = (unsigned char *)browser();
        if (elapsed() > 20000 && !g_retried && b) {
            xlog("no replay yet (browser flags badId %d notFound %d watchFailed %d) - retrying", b[0x37], b[0x39], b[0x3a]);
            g_retried = 1;
            search_and_watch(g_clips[g_cur].replayId);
        } else if (elapsed() > 90000) {
            g_loadedFolder[0] = 0;
            fail_clip(b && b[0x39] ? "replay not found on disk" : "replay did not load");
        }
        break;
    }
    case S_SETTLE: {
        if (g_probe) { probe_camera(); if (elapsed() < 30000) break; }
        if (elapsed() < 1000) break;
        /* the top-bar portraits get their names a moment after the HUD exists; continue as soon as they do */
        void *tb = toolbar();
        void **begin = (void **)rd(tb, 100), **end = (void **)rd(tb, 0x68);
        BOOL named = begin && end > begin && rd(begin[0], 0x1c) && wstr_at((char *)rd(begin[0], 0x1c) + 0x68)[0];
        if ((named && elapsed() > 1500) || elapsed() > 6000) enter(S_FOLLOW);
        break;
    }
    case S_FOLLOW: {
        const Clip *c = &g_clips[g_cur];
        /* see refollow= in the header; camera=frame looks players up after its jumps, so the first one too */
        if ((c->camera == CAM_FRAME || (c->camera == CAM_FOLLOW && c->player[0])) &&
            c->refollow && g_refollowed != g_cur && c->start > 1.5 && time_dock()) {
            *replay_clock() = (float)(c->start - 1.0);
            if (*(unsigned char *)((char *)time_dock() + 0x10)) set_paused(0);
            xlog("refollow: jumping to %.1f before choosing the player", c->start - 1.0);
            enter(S_REFOLLOW);
            break;
        }
        if (c->camera == CAM_FRAME) { g_fk = 0; g_fphase = 0; g_fn = 0; enter(S_FRAME); break; }
        if (c->camera != CAM_FOLLOW || !c->player[0]) { enter(S_EXPORT); break; }
        int slot = find_player_slot(c->player, FALSE);
        if (slot < 0) {
            if (elapsed() > 45000) { find_player_slot(c->player, TRUE); fail_clip("player not found in replay"); }
            break;
        }
        find_player_slot(c->player, TRUE);
        ((SelectPlayer_t)VA(A_SELECT_PLAYER))(toolbar(), NULL, slot);
        xlog("following slot %d (%ls)", slot, c->player);
        enter(S_EXPORT);
        break;
    }
    case S_REFOLLOW: {                               /* wait until the replay is at the jump target */
        const Clip *c = &g_clips[g_cur];
        if (elapsed() < 1000) break;
        if (*replay_clock() < c->start - 1.05 && elapsed() < 8000) break;
        xlog("refollow: replay clock %.2f", *replay_clock());
        g_refollowed = g_cur;
        enter(S_FOLLOW);
        break;
    }
    case S_FRAME:                                    /* camera=frame: measure, then export as position */
        frame_step(&g_clips[g_cur]);
        break;
    case S_EXPORT: {
        if (elapsed() < 1000) break;                     /* camera switch takes effect */
        {   /* Gameplay messages carry the game time they were created at: after a jump back they stay on screen
               until the replay passes that time again, so "Double Kill" from a later moment would be recorded
               at the start. Forward jumps are harmless. If this replay already played past the clip's start
               (frame measurements, an earlier clip), load it again. */
            const Clip *c = &g_clips[g_cur];
            if (g_cleanStart && c->flags[3] && g_furthest > c->start + 0.5) {
                xlog("reloading the replay first (it already played up to %.1f; clip starts at %.1f)", g_furthest, c->start);
                g_loadedFolder[0] = 0;
                enter(S_LOAD);
                break;
            }
        }
        char prev[MAX_PATH];
        newest_output(g_loadedFolder, prev, &g_prevTime);
        start_export(&g_clips[g_cur]);
        g_encFrames0 = g_frames; g_videoWrites = 0; g_audioPeaks = 0; g_audioClamped = 0; g_badSoundFrames = 0; g_limGain = 1.0f;
        enter(S_WAIT_ENC);
        break;
    }
    case S_WAIT_ENC: {
        if (g_probe) probe_camera();
        if (elapsed() % 500 > 40) break;
        char out[MAX_PATH]; FILETIME t;
        newest_output(g_loadedFolder, out, &t);
        if (out[0] && CompareFileTime(&t, &g_prevTime) > 0 && !temp_files_exist(g_loadedFolder) && elapsed() > 4000) {
            xlog("clip %s done -> %s (%lu ms, %lu game-loop frames, %ld video frames, sound: %ld loud moments limited, %ld clamped, %ld broken sound frames silenced)",
                 g_clips[g_cur].id, out, elapsed(), g_frames - g_encFrames0, g_videoWrites, g_audioPeaks, g_audioClamped, g_badSoundFrames);
            if (g_clips[g_cur].start + g_clips[g_cur].dur > g_furthest) g_furthest = (float)(g_clips[g_cur].start + g_clips[g_cur].dur);
            result("done %s %s", g_clips[g_cur].id, out);
            g_cur++;
            enter(S_NEXT);
        } else if (elapsed() > 900000) fail_clip("export timed out");
        break;
    }
    case S_NEXT:
        if (elapsed() < 1000) break;                     /* encoder finalisation thread (temp files are gone) */
        if (g_serverDir[0]) {                            /* server: honour "quit" between clips too */
            char quit[MAX_PATH]; snprintf(quit, MAX_PATH, "%s\\quit", g_serverDir);
            if (GetFileAttributesA(quit) != INVALID_FILE_ATTRIBUTES) {
                DeleteFileA(quit);
                for (; g_cur < g_nclips; g_cur++) result("fail %s server stopped", g_clips[g_cur].id);
                enter(S_QUIT);
                break;
            }
        }
        if (g_cur >= g_nclips) { xlog("all %d clips processed", g_nclips); enter(S_DONE); break; }
        if (!strcmp(g_clips[g_cur].folder, g_loadedFolder) && g_hud) enter(S_FOLLOW);   /* same replay */
        else enter(S_LOAD);
        break;
    case S_DONE:
        if (elapsed() < 2000) break;
        if (g_serverDir[0]) {                            /* server: report, archive the job, wait for the next */
            char done[MAX_PATH];
            result("jobdone");
            snprintf(done, MAX_PATH, "%s.done", g_jobPath);
            MoveFileExA(g_jobPath, done, MOVEFILE_REPLACE_EXISTING);
            g_jobActive = FALSE;
            server_log_path();
            xlog("server: job finished, waiting for the next");
            enter(S_IDLE);
        } else if (elapsed() > 5000) enter(S_QUIT);
        break;
    case S_IDLE:
        if (elapsed() < 1000) break;
        g_t0 = GetTickCount();
        if (take_next_job()) {
            apply_mute(FALSE);
            void *b = browser();
            if (b) reload_replays_from_disk(b);          /* pick up replays recorded since the last job */
            g_loadedFolder[0] = 0;                        /* always (re)load the first replay of a job */
            enter(S_LOAD);
        }
        break;
    case S_QUIT:
        if (!g_serverDir[0] || g_jobActive) result("exit");
        xlog("exiting game");
        g_mute = 0; apply_mute(TRUE);
        ExitProcess(0);
        break;
    }
}

/* ---------------------------------------------------------------- startup */
static BOOL parse_cmdline(void) {
    int argc; wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    BOOL ok = FALSE;
    for (int i = 1; argv && i + 1 < argc; i++)
        if (!_wcsicmp(argv[i], L"-nautsjob")) {
            WideCharToMultiByte(CP_ACP, 0, argv[i + 1], -1, g_jobPath, MAX_PATH, NULL, NULL);
            ok = TRUE;
        } else if (!_wcsicmp(argv[i], L"-nautswindow")) {
            swscanf(argv[i + 1], L"%dx%d", &g_winW, &g_winH);
        } else if (!_wcsicmp(argv[i], L"-nautsofflinewait")) {
            g_offlineWait = _wtoi(argv[i + 1]);
        } else if (!_wcsicmp(argv[i], L"-nautsserver")) {
            WideCharToMultiByte(CP_ACP, 0, argv[i + 1], -1, g_serverDir, MAX_PATH, NULL, NULL);
            ok = TRUE;
        }
    for (int i = 1; argv && i < argc; i++)
        if (!_wcsicmp(argv[i], L"-nautshidden")) g_hidden = TRUE;
        else if (!_wcsicmp(argv[i], L"-nautscorner")) g_offscreen = TRUE;
        else if (!_wcsicmp(argv[i], L"-nautsoffline")) g_offline = 1;
        else if (!_wcsicmp(argv[i], L"-nautsnooffline")) g_offline = 0;
        else if (!_wcsicmp(argv[i], L"-nautsdiag")) g_diag = TRUE;
        else if (!_wcsicmp(argv[i], L"-nautsmute")) g_mute = 1;
        else if (!_wcsicmp(argv[i], L"-nautsnoservers")) g_noNet = TRUE;
    LocalFree(argv);
    return ok;
}

static BOOL check_build(void) {
    for (size_t i = 0; i < sizeof EXPECT / sizeof EXPECT[0]; i++)
        if (memcmp((void *)VA(EXPECT[i].va), EXPECT[i].bytes, EXPECT[i].n)) {
            xlog("unexpected code at %08X - this is not game build 423, exporter disabled", (unsigned)EXPECT[i].va);
            return FALSE;
        }
    return TRUE;
}

/* ---------------------------------------------------------------- projectile angles in replays
   The replay format stores the angle of world animations (bullets, rockets, turret shots ...) as 0..360 degrees in
   7 bits (ReplayFormatSettings, the group at +0x14c), but the game records the sprite angle in -180..180: every
   negative angle - any shot aimed downwards - is clamped to 0/360 and plays back level. The positions are recorded
   fine, so for animation types the replay shows rotating, a recorded angle of 0/360 is replaced by the direction of
   movement. Hooked: the angle-track lookup (FUN_006b58b0, thiscall(track, float *out), time in xmm2) in the world-
   animation visualiser FUN_007dc990; ebx = the animation record (+0x4c position track, +0x5c angle track, +0x2c
   animation id, +0x0c/+0x1c start/end), esi = its visual (+0x18 sprite: +0x10 angle, +0x44 mirrored). */
#define A_ANIM_ANGLE_CALL 0x7dcb7b
#define A_TRACK_FLOAT     0x6b58b0
#define A_TRACK_POS       0x6b59e0
#define MIN_BULLET_SPEED  0.15f                           /* world units per second (1 unit ~ 1000 px at 1080p) */
static uintptr_t g_trackFloat, g_trackPos;
static int   g_rotAnim[256], g_nRotAnim;                  /* animation ids seen with a real (non-0/360) angle */
static char *g_loggedRec[64]; static int g_nLoggedRec;

__declspec(naked) static float *__cdecl track_pos(char *track, float t, float *out) {
    __asm {
        mov ecx, [esp+4]
        movss xmm2, [esp+8]
        push dword ptr [esp+12]
        call dword ptr [g_trackPos]
        ret
    }
}
__declspec(naked) static float *__cdecl track_float(char *track, float t, float *out) {
    __asm {
        mov ecx, [esp+4]
        movss xmm2, [esp+8]
        push dword ptr [esp+12]
        call dword ptr [g_trackFloat]
        ret
    }
}
/* per animation template: samples (moving, angle not 0/360) whose angle followed the movement, and the others */
static int g_tplId[1024], g_tplHit[1024], g_tplMiss[1024], g_nTpl;
static int rot_anim_known(int anim) {
    for (int i = 0; i < g_nRotAnim; i++) if (g_rotAnim[i] == anim) return 1;
    return 0;
}
static void tpl_sample(int anim, int follows, float a) {
    int i = 0;
    while (i < g_nTpl && g_tplId[i] != anim) i++;
    if (i == g_nTpl) { if (g_nTpl == 1024) return; g_tplId[g_nTpl++] = anim; }
    if (follows) g_tplHit[i]++; else g_tplMiss[i]++;
    if (!rot_anim_known(anim) && g_nRotAnim < 256 && g_tplHit[i] >= 3 && g_tplHit[i] >= 4 * g_tplMiss[i]) {
        g_rotAnim[g_nRotAnim++] = anim;
        if (g_angleLog) xlog("angles: animation %d rotates (%d of %d samples follow the movement, last %.1f)",
                             anim, g_tplHit[i], g_tplHit[i] + g_tplMiss[i], a);
    }
}
static float angle_diff(float a, float b) {
    float d = fmodf(fabsf(a - b), 360.0f);
    return d > 180.0f ? 360.0f - d : d;
}
/* Learn which animation templates rotate with their movement from every animation record of a replay block (once
   per block), so that the first shots of a clip are fixed too: a moving record whose recorded angle is not 0/360
   and matches its direction of movement (either mirror convention). */
static char *g_scannedBlock[32]; static int g_nScanned;
static void learn_block(char *block) {
    for (int i = 0; i < 32; i++) if (g_scannedBlock[i] == block) return;
    g_scannedBlock[g_nScanned++ % 32] = block;
    char **b = *(char ***)(block + 0xf0), **e = *(char ***)(block + 0xf4);
    if (!b || e < b || e - b > 100000) return;
    for (char **p = b; p < e; p++) {
        char *rec = *p;
        int anim = *(int *)(rec + 0x20);
        if (rot_anim_known(anim) || g_nRotAnim >= 256) continue;
        float s = *(float *)(rec + 0xc), en = *(float *)(rec + 0x1c);
        for (int k = 1; k <= 3; k++) {
            float t = s + (en - s) * k / 4.0f, a, p0[2], p1[2], *r;
            if (en - s < 0.2f) break;
            r = track_float(rec + 0x5c, t, &a); a = *r;
            if (a < 1.5f || a > 358.5f) continue;
            r = track_pos(rec + 0x4c, t - 0.05f, p0); p0[0] = r[0]; p0[1] = r[1];
            r = track_pos(rec + 0x4c, t + 0.05f, p1); p1[0] = r[0]; p1[1] = r[1];
            float dx = p1[0] - p0[0], dy = p1[1] - p0[1];
            if (sqrtf(dx * dx + dy * dy) / 0.1f <= MIN_BULLET_SPEED) continue;
            tpl_sample(anim, angle_diff(a, atan2f(dy, dx) * 57.29578f) < 15.0f ||
                             angle_diff(a, -atan2f(dy, -dx) * 57.29578f) < 15.0f, a);
        }
    }
}
/* A record that was level for its whole life while flying in a straight line at constant speed is a bullet whose
   (downward) angle was lost, even if no shot of its kind was ever recorded at a real angle (turrets mounted high
   only fire downwards). Falling things speed up or curve, and are left alone. Cached per record. */
static char *g_straightRec[64]; static float g_straightStart[64]; static signed char g_straightVal[64];
static int g_nStraight;
static int tpl_rotates_randomly(int anim) {   /* its non-level angles mostly don't follow the movement */
    for (int i = 0; i < g_nTpl; i++)
        if (g_tplId[i] == anim) return g_tplMiss[i] >= 3 && g_tplMiss[i] > g_tplHit[i];
    return 0;
}
static int straight_level_flight(char *rec) {
    if (tpl_rotates_randomly(*(int *)(rec + 0x20))) return 0;
    for (int i = 0; i < 64; i++)
        if (g_straightRec[i] == rec && g_straightStart[i] == *(float *)(rec + 0xc)) return g_straightVal[i];
    float s = *(float *)(rec + 0xc), e = *(float *)(rec + 0x1c), px[5], py[5], *r;
    int ok = e - s >= 0.15f && e - s <= 2.5f;                 /* bullets are short-lived (drifting smoke isn't) */
    for (int k = 0; ok && k < 5; k++) {
        float t = s + (e - s) * (0.1f + 0.2f * k), a, p[2];
        r = track_float(rec + 0x5c, t, &a); a = *r;
        if (!(a < 1.5f || a > 358.5f)) ok = 0;
        r = track_pos(rec + 0x4c, t, p); px[k] = r[0]; py[k] = r[1];
    }
    if (ok) {
        float dt = (e - s) * 0.2f, v0 = 0, ang0 = 0;
        for (int k = 0; ok && k < 4; k++) {
            float dx = px[k + 1] - px[k], dy = py[k + 1] - py[k], v = sqrtf(dx * dx + dy * dy) / dt;
            float ang = atan2f(dy, dx) * 57.29578f;
            if (k == 0) { v0 = v; ang0 = ang; if (v < MIN_BULLET_SPEED) ok = 0; }
            else if (fabsf(v - v0) > 0.15f * v0 || angle_diff(ang, ang0) > 4.0f) ok = 0;
        }
    }
    g_straightRec[g_nStraight % 64] = rec; g_straightStart[g_nStraight % 64] = s; g_straightVal[g_nStraight % 64] = (signed char)ok; g_nStraight++;
    return ok;
}
static void __cdecl angle_fix(float *out, char *atrack, char *rec, char *vis, float t, char *block) {
    float a = *out, p0[2], p1[2], t0 = t - 0.05f, t1 = t + 0.05f;
    float start = *(float *)(rec + 0xc), end = *(float *)(rec + 0x1c);
    int anim = *(int *)(rec + 0x20);                     /* animation template (the visuals are pooled by it) */
    (void)atrack;
    if (block) learn_block(block);
    float clock = block ? t + *(float *)(block + 0x10) : t;   /* replay time (t is relative to the block) */
    if (t0 < start) t0 = start;
    if (t1 > end) t1 = end;
    if (t1 - t0 < 0.02f) return;
    float *r = track_pos(rec + 0x4c, t0, p0); p0[0] = r[0]; p0[1] = r[1];
    r = track_pos(rec + 0x4c, t1, p1); p1[0] = r[0]; p1[1] = r[1];
    float dx = p1[0] - p0[0], dy = p1[1] - p0[1], speed = sqrtf(dx * dx + dy * dy) / (t1 - t0);
    char *spr = vis ? *(char **)(vis + 0x18) : NULL;
    int mirrored = spr ? *(unsigned char *)(spr + 0x44) : -1;
    /* the sprite angle of a bullet: atan2(dy, dx), or -atan2(dy, -dx) when the sprite is mirrored (moving left) */
    float move = mirrored == 1 ? -atan2f(dy, -dx) * 57.29578f : atan2f(dy, dx) * 57.29578f;
    int level = a < 1.5f || a > 358.5f;
    float fixed = a;
    /* only angles the recorder clamped: a sprite that is not mirrored and points below the horizontal (mirrored
       sprites are stored as -angle, and those were wrapped correctly) */
    if (g_fixAngles && level && speed > MIN_BULLET_SPEED && mirrored != 1 && move < -2.0f &&
        (rot_anim_known(anim) || straight_level_flight(rec))) {
        fixed = move;
        *out = fixed;
    }
    if (anim == g_angleForce) *out = 90.0f;
    if (g_angleLog) {
        int seen = 0;
        for (int i = 0; i < g_nLoggedRec; i++) if (g_loggedRec[i] == rec) seen = 1;
        if (!seen && speed > MIN_BULLET_SPEED) {
            g_loggedRec[g_nLoggedRec++ % 64] = rec; if (g_nLoggedRec > 64) g_nLoggedRec = 64;
            xlog("angles: anim %d t %.2f recorded %.1f movement %.1f (dx %.2f dy %.2f, speed %.1f) mirrored %d -> %.1f",
                 anim, clock, a, atan2f(dy, dx) * 57.29578f, dx, dy, speed, mirrored, fixed);
        }
    }
}
__declspec(naked) static void angle_thunk(void) {
    __asm {
        push ebp
        mov ebp, esp
        sub esp, 8
        movss [ebp-4], xmm2
        mov [ebp-8], ecx
        push ebx
        push esi
        push edi
        push dword ptr [ebp+8]
        call dword ptr [g_trackFloat]
        mov ecx, [ebp]
        push dword ptr [ecx+8]
        push dword ptr [ebp-4]
        push esi
        push ebx
        push dword ptr [ebp-8]
        push eax
        call angle_fix
        add esp, 24
        mov eax, [ebp+8]
        pop edi
        pop esi
        pop ebx
        movss xmm2, [ebp-4]
        mov esp, ebp
        pop ebp
        ret 4
    }
}
static void patch_angles(void) {
    unsigned char *call = (unsigned char *)VA(A_ANIM_ANGLE_CALL);
    g_trackFloat = VA(A_TRACK_FLOAT); g_trackPos = VA(A_TRACK_POS);
    if (call[0] != 0xE8 || (uintptr_t)(call + 5) + *(int *)(call + 1) != g_trackFloat) {
        xlog("unexpected code at the animation angle lookup - projectile angles not fixed");
        return;
    }
    unsigned char c[5] = {0xE8};
    *(int *)(c + 1) = (int)((uintptr_t)angle_thunk - (uintptr_t)(call + 5));
    patch_bytes((uintptr_t)call, c, 5);
}

static void activate(void) {
    g_base = (uintptr_t)GetModuleHandleW(NULL);
    if (g_serverDir[0]) {
        CreateDirectoryA(g_serverDir, NULL);
        server_log_path();
        snprintf(g_resPath, MAX_PATH, "%s\\server.result", g_serverDir);
    } else {
        snprintf(g_logPath, MAX_PATH, "%s.log", g_jobPath);
        snprintf(g_resPath, MAX_PATH, "%s.result", g_jobPath);
    }
    DeleteFileA(g_resPath);
    char exe[MAX_PATH]; GetModuleFileNameA(NULL, exe, MAX_PATH);
    *strrchr(exe, '\\') = 0;
    snprintf(g_encDir, MAX_PATH, "%s\\Data\\ReplayEncoder", exe);
    xlog("nauts_export: %s %s, exe base %p", g_serverDir[0] ? "server" : "job", g_serverDir[0] ? g_serverDir : g_jobPath, (void *)g_base);
    if (!check_build()) { result("error wrong-game-build"); return; }
    {   static const unsigned char mov[] = {0xC7, 0x46, 0x38};
        unsigned char w = *(unsigned char *)(VA(A_ID_WIDTH_MOV) + 3);
        if (memcmp((void *)VA(A_ID_WIDTH_MOV), mov, 3) || (w != 0x40 && w != 0x1E)) {
            xlog("unexpected code at the player-id width mov - not build 423"); result("error wrong-game-build"); return;
        }
    }
    if (*(unsigned char *)VA(A_X264_HIGH_FLAGS_PUSH) != 0x68 || *(uintptr_t *)(VA(A_X264_HIGH_FLAGS_PUSH) + 1) != VA(A_X264_HIGH_FLAGS)) {
        xlog("unexpected code at the x264 flags push - not build 423"); result("error wrong-game-build"); return;
    }
    if (!g_serverDir[0]) {
        if (!load_job()) { xlog("job has no clips"); result("error empty-job"); return; }
        xlog("job: %d clips", g_nclips);
        g_jobActive = TRUE;
    }
    patch_iat("SDL.dll", "SDL_GetAppState", (void *)fake_GetAppState);
    if (g_winW > 0 && g_winH > 0)
        g_realSetVideoMode = (void *(__cdecl *)(int, int, int, unsigned))patch_iat("SDL.dll", "SDL_SetVideoMode", (void *)fake_SetVideoMode);
    patch_iat("KERNEL32.dll", "OpenMutexW", (void *)fake_OpenMutexW);
    g_realWriteFile = (BOOL (WINAPI *)(HANDLE, LPCVOID, DWORD, LPDWORD, LPOVERLAPPED))patch_iat("KERNEL32.dll", "WriteFile", (void *)paced_WriteFile);
    if (!g_realWriteFile) g_realWriteFile = WriteFile;
    g_realCreateProcessA = (BOOL (WINAPI *)(LPCSTR, LPSTR, LPSECURITY_ATTRIBUTES, LPSECURITY_ATTRIBUTES, BOOL, DWORD, LPVOID, LPCSTR,
                            LPSTARTUPINFOA, LPPROCESS_INFORMATION))patch_iat("KERNEL32.dll", "CreateProcessA", (void *)quiet_CreateProcessA);
    if (!g_realCreateProcessA) g_realCreateProcessA = CreateProcessA;
    if (g_noNet) {
        static const unsigned char cb[] = {0xC6, 0x41, 0x2C, 0x01}, zero[] = {0};
        if (!memcmp((void *)VA(A_SERVERS_CONNECTED_CB), cb, 4)) {
            patch_bytes(VA(A_SERVERS_CONNECTED_CB) + 3, zero, 1);
            xlog("test: Steam's servers-connected callback is ignored (-nautsnoservers)");
        }
        static const unsigned char mov1[] = {0xB8, 0x01, 0x00, 0x00, 0x00};
        if (!memcmp((void *)VA(A_LOGGED_ON_AT_START), mov1, 5)) patch_bytes(VA(A_LOGGED_ON_AT_START) + 1, zero, 1);
    }
    apply_mute(FALSE);
    static const unsigned char ret[] = {0xC3};                /* export runs never write the save game, */
    patch_bytes(VA(A_SAVEGAME_SAVE), ret, 1);                 /* so parallel instances can't corrupt it */
    if (g_fixAudio) patch_pcm_loop();
    if (g_fixAngles || g_angleLog) patch_angles();
    static const unsigned char ret4[] = {0xC2, 0x04, 0x00};   /* never show the "recording finished" popup: */
    patch_bytes(VA(A_ENCODING_DONE_POPUP), ret4, 3);          /* it would be recorded into the next clip    */
    {   static const unsigned char entryPrologue[] = {0x55, 0x8b, 0xec, 0x56, 0x8b, 0x75, 0x08};
        if (!memcmp((void *)VA(A_ENTRY_EXECUTE), entryPrologue, 7))
            g_entryTramp = hookN(VA(A_ENTRY_EXECUTE), 7, (void *)entry_detour);
        else xlog("unexpected code at the menu entry execute - offline mode unavailable");
    }
    g_hudTramp = hook5(VA(A_HUD_BUILD), (void *)hud_detour);
    g_frameTramp = hook5(VA(A_FRAME_UPDATE), (void *)frame_detour);
    if (!g_serverDir[0]) apply_encoder_flags();
    g_t0 = GetTickCount();
    xlog("hooks installed");
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID r) {
    (void)r;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(h);
        BOOL active = parse_cmdline();
        HANDLE t = CreateThread(NULL, 0, unmute_leftovers, NULL, 0, NULL);   /* runs after the loader lock */
        if (t) CloseHandle(t);
        if (active) activate();
    }
    return TRUE;
}
