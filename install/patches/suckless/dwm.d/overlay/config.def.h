/* See LICENSE file for copyright and license details. */

#include <X11/XF86keysym.h>
/* Run `xev` and press a multimedia key to get its symbol name. */

/* The scripts directory placeholder below is substituted by install.sh. */
#define MINX_CONTROL(name, arg) { "$SCRIPTS_DIR/minx-control", name, arg, NULL }
#define MINX_LAUNCHER(name)     { "$SCRIPTS_DIR/minx-launcher", name, NULL }

/* Control scripts */

static const char *control_brightness_down[]   = MINX_CONTROL("brightness" , "dec"         );
static const char *control_brightness_up[]     = MINX_CONTROL("brightness" , "inc"         );
static const char *control_display[]           = MINX_CONTROL("display"    , ""            );
static const char *control_keyboard[]          = MINX_CONTROL("keyboard"   , ""            );
static const char *control_lock_screen[]       = MINX_CONTROL("lockscreen" , "lock-now"    );
static const char *control_media_next[]        = MINX_CONTROL("media"      , "next"        );
static const char *control_media_play_pause[]  = MINX_CONTROL("media"      , "play-pause"  );
static const char *control_media_previous[]    = MINX_CONTROL("media"      , "previous"    );
static const char *control_media_stop[]        = MINX_CONTROL("media"      , "stop"        );
static const char *control_menu[]              = MINX_CONTROL("menu"       , ""            );
static const char *control_microphone_toggle[] = MINX_CONTROL("microphone" , ""            );
static const char *control_screenshot[]        = MINX_CONTROL("screenshot" , ""            );
static const char *control_volume_down[]       = MINX_CONTROL("volume"     , "dec"         );
static const char *control_volume_mute[]       = MINX_CONTROL("volume"     , "toggle-mute" );
static const char *control_volume_up[]         = MINX_CONTROL("volume"     , "inc"         );
static const char *control_wifi[]              = MINX_CONTROL("wifi"       , ""            );
static const char *show_sysinfo[]              = MINX_CONTROL("sysinfo"    , ""            );

/* Launchers */

static const char *launch_custom1[]       = MINX_LAUNCHER("custom1"       );
static const char *launch_custom2[]       = MINX_LAUNCHER("custom2"       );
static const char *launch_custom3[]       = MINX_LAUNCHER("custom3"       );
static const char *launch_custom4[]       = MINX_LAUNCHER("custom4"       );
static const char *launch_custom5[]       = MINX_LAUNCHER("custom5"       );
static const char *launch_custom6[]       = MINX_LAUNCHER("custom6"       );
static const char *launch_custom7[]       = MINX_LAUNCHER("custom7"       );
static const char *launch_custom8[]       = MINX_LAUNCHER("custom8"       );
static const char *launch_custom9[]       = MINX_LAUNCHER("custom9"       );
static const char *launch_custom0[]       = MINX_LAUNCHER("custom0"       );

static const char *launch_calendar[]      = MINX_LAUNCHER("calendar"      );
static const char *launch_explorer[]      = MINX_LAUNCHER("file_explorer" );
static const char *launch_mail[]          = MINX_LAUNCHER("mail"          );
static const char *launch_notes[]         = MINX_LAUNCHER("notes"         );
static const char *launch_otpmenu[]       = MINX_LAUNCHER("otpmenu"       );
static const char *launch_passmenu[]      = MINX_LAUNCHER("passmenu"      );
static const char *launch_qb_profile1[]   = MINX_LAUNCHER("qb_profile1"   );
static const char *launch_qb_profile2[]   = MINX_LAUNCHER("qb_profile2"   );
static const char *launch_qb_profile3[]   = MINX_LAUNCHER("qb_profile3"   );
static const char *launch_qb_profile4[]   = MINX_LAUNCHER("qb_profile4"   );
static const char *launch_qb_profiles[]   = MINX_LAUNCHER("qb_profiles"   );
static const char *launch_reference[]     = MINX_LAUNCHER("reference"     );
static const char *launch_terminal[]      = MINX_LAUNCHER("terminal"      );
static const char *launch_tmux_sessions[] = MINX_LAUNCHER("tmux_sessions" );
static const char *launch_tt_shell[]      = MINX_LAUNCHER("tt_shell"      );
static const char *launch_txtclip[]       = MINX_LAUNCHER("txtclip"       );

/* Appearance */
static const unsigned int borderpx = 1;  /* border pixel of windows */
static const unsigned int snap     = 32; /* snap pixel */
static const int showbar           = 1;  /* 0 means no bar */
static const int topbar            = 0;  /* 0 means bottom bar */
static const int selmaxpct         = 50; /* max % of title area for the focused client */
static const char *fonts[]         = { "JetBrainsMono Nerd Font:size=10" };

/* Colors */
static const char col_gray5[]  = "#999999";
static const char col_red[]    = "#ff0000";
static const char col_yellow[] = "#ffff00";
static const char col_green[]  = "#00ff00";

static const char Background[] = "#000000";
static const char Foreground[] = "#019999";
static const char Title[]      = "#ffb86c";
static const char Border[]     = "#bd93f9";

/*
 * Color schemes.
 *
 * Status scripts (xsetroot -name) select a scheme with a control byte, and
 * the byte value is the position of the scheme in the Scheme enum in dwm.c
 * (statuscolors patch):
 *
 *   \x01 Norm   \x02 Sel   \x03 Warn   \x04 Urgent   \x05 Ready
 *   \x06 Sel2   \x07 Norm2 \x08 Sep
 *
 * Sel2 / Norm2 / Sep are used by the window list in the bar (awesomebar);
 * Sep is the divider between entries and isn't meant for status text.
 * Do not reorder the enum: your scripts depend on it.
 */
/* divider scheme, one past the last scheme in the enum in dwm.c */
enum { SchemeSep = SchemeNorm2 + 1 };

static const char *colors[][3] = {
	/*                 fg          bg          border */
	[SchemeNorm]   = { Foreground, Background, Background },
	[SchemeSel]    = { Title,      Background, Border     },
	[SchemeWarn]   = { col_yellow, Background, Background },
	[SchemeUrgent] = { col_red,    Background, Background },
	[SchemeReady]  = { col_green,  Background, Background },
	[SchemeSel2]   = { col_green,  Background, Background },
	[SchemeNorm2]  = { col_gray5,  Background, Background },
    [SchemeSep]    = { Border,     Background, Background }, /* fg = line colour */
};

/* Tags */
static const char *tags[] = { "1", "2", "3", "4", "5", "6", "7" };

static const Rule rules[] = {
	/* xprop:
	 * WM_CLASS(STRING) = instance, class
	 * WM_NAME(STRING)  = title
	 *
	 * { class, instance, title, tags mask, isfloating, monitor }
	 */

	/* ssh */
	{ "ssh-remote" , NULL , NULL , 1 << 0 , 0 , -1 } ,

	/* Music */
	{ "Spotify"    , NULL , NULL , 1 << 4 , 0 , -1 } ,

	/* Browsers */
	{ "Chromium"    , NULL , NULL , 1 << 6 , 0 , -1 } ,
	{ "firefox-esr" , NULL , NULL , 1 << 6 , 0 , -1 } ,
	{ "librewolf"   , NULL , NULL , 1 << 6 , 0 , -1 } ,
	{ "qutebrowser" , NULL , NULL , 1 << 6 , 0 , -1 } ,

	/* Floating by title */
	{ NULL       , NULL , "mail"      , 0 , 0 , -1 } ,
	{ NULL       , NULL , "tt"        , 0 , 1 , -1 } ,
	{ NULL       , NULL , "reference" , 0 , 1 , -1 } ,
	{ NULL       , NULL , "notes"     , 0 , 1 , -1 } ,
	{ NULL       , NULL , "txtclip"   , 0 , 1 , -1 } ,
	{ "qbeditor" , NULL , NULL        , 0 , 1 , -1 } ,
};

/* Layouts */
static const float mfact        = 0.55; /* factor of master area size [0.05..0.95] */
static const int nmaster        = 1;    /* number of clients in master area */
static const int resizehints    = 0;    /* 1 means respect size hints in tiled resizals */
static const int lockfullscreen = 0;    /* 1 will force focus on the fullscreen window */
static const int refreshrate    = 120;  /* refresh rate (per second) for client move/resize */

static const Layout layouts[] = {
	/* symbol  arrange */
	{ "[M]", monocle }, /* first entry is default */
	{ "[|]", tile    },
	{ "><>", NULL    }, /* no layout function means floating behavior */
};

/* Key definitions */
#define MODKEY Mod4Mask
#define TAGKEYS(KEY, TAG) \
	{ MODKEY                      , KEY , view       , {.ui = 1 << TAG}} , \
	{ MODKEY|ControlMask          , KEY , toggleview , {.ui = 1 << TAG}} , \
	{ MODKEY|Mod1Mask             , KEY , tag        , {.ui = 1 << TAG}} , \
	{ MODKEY|Mod1Mask|ControlMask , KEY , toggletag  , {.ui = 1 << TAG}} ,

/* A tag is simply a label placed on windows.
 * A window may have one or more tags.
 * A profile4flow is the arrangement of windows from one or more tags.
 * dwm refers to a profile4flow as a view. */

/* helper for spawning shell commands in the pre dwm-5.0 fashion */
#define SHCMD(cmd) { .v = (const char*[]){ "/bin/sh", "-c", cmd, NULL }}

/* commands */
static char dmenumon[8]; /* component of dmenucmd, manipulated in spawn() */
static const char *dmenucmd[] = { "rofi", "-show", "drun", NULL };
static const char *roficmd[]  = { "rofi", "-show", "window", NULL };

#include "movestack.c"

static const Key keys[] = {
	TAGKEYS(XK_1, 0)
	TAGKEYS(XK_2, 1)
	TAGKEYS(XK_3, 2)
	TAGKEYS(XK_4, 3)
	TAGKEYS(XK_5, 4)
	TAGKEYS(XK_6, 5)
	TAGKEYS(XK_7, 6)
	TAGKEYS(XK_8, 7)
	TAGKEYS(XK_9, 8)

	/* modifier                    key            function        argument */

	/* Tags and views */

	{ MODKEY , XK_backslash , view , { 0      } } ,
	{ MODKEY , XK_Return    , zoom , { 0      } } ,
	{ MODKEY , XK_0         , view , { .ui=~0 } } ,

	/* Windows */

	{ MODKEY           , XK_j , focusstack , { .i = +1          } } ,
	{ MODKEY           , XK_k , focusstack , { .i = -1          } } ,
	{ MODKEY           , XK_i , incnmaster , { .i = +1          } } ,
	{ MODKEY           , XK_d , incnmaster , { .i = -1          } } ,
	{ MODKEY           , XK_h , setmfact   , { .f = -0.05       } } ,
	{ MODKEY           , XK_l , setmfact   , { .f = +0.05       } } ,
	{ MODKEY           , XK_m , setlayout  , { .v = &layouts[0] } } ,
	{ MODKEY           , XK_t , setlayout  , { .v = &layouts[1] } } ,
	{ MODKEY           , XK_f , setlayout  , { .v = &layouts[2] } } ,
	{ MODKEY|ShiftMask , XK_j , movestack  , { .i = +1          } } ,
	{ MODKEY|ShiftMask , XK_k , movestack  , { .i = -1          } } ,

	/* Monitors */

	{ MODKEY          , XK_comma  , focusmon , { .i = -1 } } ,
	{ MODKEY          , XK_period , focusmon , { .i = +1 } } ,
	{ MODKEY|Mod1Mask , XK_comma  , tagmon   , { .i = -1 } } ,
	{ MODKEY|Mod1Mask , XK_period , tagmon   , { .i = +1 } } ,

	/* Commands */

	{ MODKEY|ControlMask|ShiftMask , XK_q                     , quit       , { 0                              } } ,
	{ MODKEY                       , XK_w                     , killclient , { 0                              } } ,
	{ MODKEY                       , XK_b                     , togglebar  , { 0                              } } ,
	{ MODKEY                       , XK_F9                    , spawn      , { .v = show_sysinfo              } } ,
	{ 0                            , XK_Print                 , spawn      , { .v = control_screenshot        } } ,
	{ 0                            , XF86XK_AudioMute         , spawn      , { .v = control_volume_mute       } } ,
	{ 0                            , XF86XK_AudioLowerVolume  , spawn      , { .v = control_volume_down       } } ,
	{ 0                            , XF86XK_AudioRaiseVolume  , spawn      , { .v = control_volume_up         } } ,
	{ 0                            , XF86XK_AudioMicMute      , spawn      , { .v = control_microphone_toggle } } ,
	{ 0                            , XF86XK_MonBrightnessDown , spawn      , { .v = control_brightness_down   } } ,
	{ 0                            , XF86XK_MonBrightnessUp   , spawn      , { .v = control_brightness_up     } } ,
	{ 0                            , XF86XK_Display           , spawn      , { .v = control_display           } } ,
	{ 0                            , XF86XK_WLAN              , spawn      , { .v = control_wifi              } } ,
	{ MODKEY|ShiftMask             , XK_F4                    , spawn      , { .v = control_microphone_toggle } } ,
	{ MODKEY|ShiftMask             , XK_F7                    , spawn      , { .v = control_display           } } ,
	{ MODKEY|ShiftMask             , XK_F8                    , spawn      , { .v = control_wifi              } } ,
	{ MODKEY|ShiftMask             , XK_F9                    , spawn      , { .v = control_menu              } } ,
	{ MODKEY|ShiftMask             , XK_BackSpace             , spawn      , { .v = control_lock_screen       } } ,

	/* Media */

	{ MODKEY , XK_Down  , spawn , { .v = control_media_play_pause } } ,
	{ MODKEY , XK_Left  , spawn , { .v = control_media_previous   } } ,
	{ MODKEY , XK_Right , spawn , { .v = control_media_next       } } ,
	{ MODKEY , XK_Up    , spawn , { .v = control_media_stop       } } ,

	/* Launchers */

	{ MODKEY|ShiftMask , XK_0         , spawn , { .v = launch_custom0       } } ,
	{ MODKEY|ShiftMask , XK_1         , spawn , { .v = launch_custom1       } } ,
	{ MODKEY|ShiftMask , XK_2         , spawn , { .v = launch_custom2       } } ,
	{ MODKEY|ShiftMask , XK_3         , spawn , { .v = launch_custom3       } } ,
	{ MODKEY|ShiftMask , XK_4         , spawn , { .v = launch_custom4       } } ,
	{ MODKEY|ShiftMask , XK_5         , spawn , { .v = launch_custom5       } } ,
	{ MODKEY|ShiftMask , XK_6         , spawn , { .v = launch_custom6       } } ,
	{ MODKEY|ShiftMask , XK_7         , spawn , { .v = launch_custom7       } } ,
	{ MODKEY|ShiftMask , XK_8         , spawn , { .v = launch_custom8       } } ,
	{ MODKEY|ShiftMask , XK_9         , spawn , { .v = launch_custom9       } } ,

	{ MODKEY|ShiftMask , XK_Delete    , spawn , { .v = launch_qb_profile4   } } ,
	{ MODKEY|ShiftMask , XK_End       , spawn , { .v = launch_qb_profile2   } } ,
	{ MODKEY|ShiftMask , XK_Escape    , spawn , { .v = launch_qb_profiles   } } ,
	{ MODKEY|ShiftMask , XK_Home      , spawn , { .v = launch_qb_profile1   } } ,
	{ MODKEY|ShiftMask , XK_Insert    , spawn , { .v = launch_qb_profile3   } } ,
	{ MODKEY|ShiftMask , XK_Return    , spawn , { .v = launch_terminal      } } ,
	{ MODKEY           , XK_space     , spawn , { .v = roficmd              } } ,
	{ MODKEY|ShiftMask , XK_backslash , spawn , { .v = launch_tmux_sessions } } ,
	{ MODKEY|ShiftMask , XK_c         , spawn , { .v = launch_calendar      } } ,
	{ MODKEY|ShiftMask , XK_e         , spawn , { .v = launch_explorer      } } ,
	{ MODKEY|ShiftMask , XK_i         , spawn , { .v = launch_txtclip       } } ,
	{ MODKEY|ShiftMask , XK_l         , spawn , { .v = control_keyboard     } } ,
	{ MODKEY|ShiftMask , XK_m         , spawn , { .v = launch_mail          } } ,
	{ MODKEY|ShiftMask , XK_n         , spawn , { .v = launch_notes         } } ,
	{ MODKEY|ShiftMask , XK_o         , spawn , { .v = launch_otpmenu       } } ,
	{ MODKEY|ShiftMask , XK_p         , spawn , { .v = launch_passmenu      } } ,
	{ MODKEY|ShiftMask , XK_r         , spawn , { .v = launch_reference     } } ,
	{ MODKEY|ShiftMask , XK_t         , spawn , { .v = launch_tt_shell      } } ,
};

/* Button definitions */
/* click can be ClkTagBar, ClkLtSymbol, ClkStatusText, ClkWinTitle, ClkClientWin, or ClkRootWin */
static const Button buttons[] = {
	/* click         event mask  button   function        argument */
	{ ClkLtSymbol,   0,          Button1, setlayout,      {0} },
	{ ClkLtSymbol,   0,          Button3, setlayout,      { .v = &layouts[0] } },
	{ ClkWinTitle,   0,          Button2, zoom,           {0} },
	{ ClkClientWin,  MODKEY,     Button1, movemouse,      {0} },
	{ ClkClientWin,  MODKEY,     Button2, togglefloating, {0} },
	{ ClkClientWin,  MODKEY,     Button3, resizemouse,    {0} },
	{ ClkTagBar,     0,          Button1, view,           {0} },
	{ ClkTagBar,     0,          Button3, toggleview,     {0} },
	{ ClkTagBar,     MODKEY,     Button1, tag,            {0} },
	{ ClkTagBar,     MODKEY,     Button3, toggletag,      {0} },
};
