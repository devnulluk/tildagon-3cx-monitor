"""Tildagon / Spaceagon 3CX BLF and Caller ID display."""

import app
import asyncio
import json
import time
import gc

from app_components import clear_background
from events.input import Buttons, BUTTON_TYPES
from frontboards.common import FRONTBOARD_BUTTON_TYPES
from system.eventbus import eventbus
from system.patterndisplay.events import PatternDisable
from tildagonos import tildagonos

from .controller import Controller, call_colour, call_label
from .caller_layout import fit_name
from .demo import SCENARIOS, snapshot
from .http_client import get_json, post_json, StateClient, ClockError, TLSError, HTTPError
from .clock_sync import ClockSync, clock_valid, sync_clock
from .controls import ControlButtons, ControlQueue, initials, own_colour
from .expansions import ExpansionManager
from .idle import IdlePages, data_fresh
from .idle_faces import draw_idle_face
from .visuals import backdrop, team_card, speed_card, settings_row, notice_panel
from .themes import ThemeManager
from .theme_assets import ThemeAssetStore
from .theme_art import draw_theme_face
from .clocks import CLOCKS, get_clock_catalog, draw_clock_content
from .clock_assets import ClockAssetStore
from .astronomy import sky_snapshot
from .astro_faces import draw_astro_face
from .matrix import MatrixDisplay
from .christmas_photo import ChristmasPhoto
from .festive import lights as christmas_lights
from .love import partner_call, partner_active, draw_love, draw_bunny, observe_profile, partner_led
from .notifications import NotificationInbox, draw_notification, led_frame as notification_leds, urgent_eeh_colour
from .space_inputs import SpaceInputs
from .showcase import Showcase, snapshot as showcase_snapshot, demo_config as showcase_config

from .away import AwayState, draw_lock, draw_welcome, rainbow
from .focus import FocusTimer, quiet as focus_quiet, draw as draw_focus

SPEED_DIAL_KEYS = {'F':'tb','B':'pd','E':'jh','C':'sm','D':'kz'}


DEFAULT_CONFIG = {
    "demo": True, "bridge_url": "", "token": "",
    "poll_seconds": 0.75, "eeh_brightness": 0.03, "ring_brightness": 0.15, "ca_file": "ca.der",
    "control_token": "", "notify_token": "", "demo_keyboard": False,
    "idle_seconds": 60, "rotate_seconds": 12,
    "overview_on_demand": True,
    "theme": "original", "theme_auto": False, "clock_style": "original",
    "space_joystick": True, "space_touch": True, "space_proximity": False, "space_tilt": False,
}


def load_config():
    config = DEFAULT_CONFIG.copy()
    try:
        folder = __file__.replace("\\", "/").rsplit("/", 1)[0]
        with open(folder + "/config.json", "r") as handle:
            values = json.load(handle)
        if isinstance(values, dict):
            config.update(values)
    except (OSError, ValueError):
        pass
    return config


def fetch_snapshot(url, token, ca_file="ca.der", client=None):
    # TLS handshake, body read, JSON parse and close all happen in the worker.
    endpoint = url.rstrip("/") + "/v1/state"
    if client is not None:
        return client.get(endpoint, token, ca_file=ca_file, timeout=5)
    return get_json(endpoint, token, ca_file=ca_file, timeout=5)


def send_control(url, token, intent, ca_file="ca.der"):
    action = intent.get("action")
    if action not in ("call", "dnd"):
        raise ValueError("Invalid control action")
    body = {key: value for key, value in intent.items() if key != "action"}
    return post_json(url.rstrip("/") + "/v1/control/" + action, token, body,
                     ca_file=ca_file, timeout=26)


def send_notification_test(url, token, intent, ca_file="ca.der"):
    if intent.get("action") != "notify":
        raise ValueError("Invalid notification test intent")
    body = {"id": intent["id"], "title": "Spaceport online",
            "body": "Button test from Spaceagon. Calls and clocks stay on the badge.",
            "priority": 3, "type": "success", "style": "card", "icon": "check", "ttl_seconds": 30}
    return post_json(url.rstrip("/") + "/v1/notify", token, body, ca_file=ca_file, timeout=5)


class ThreeCXMonitor(app.App):
    def __init__(self):
        super().__init__()
        self.config = load_config()
        self.focus = FocusTimer()
        self._remote_ack = None
        self._report_seq = 0
        self._report_at = -10000
        self._remote_boot = __import__('binascii').hexlify(__import__('os').urandom(8)).decode()
        self._frame_counter = 0
        if self.config.get('demo') is not True:
            try:
                import settings
                for key,field,low,high in (('focus_minutes','minutes',5,90),('break_minutes','break_minutes',1,60),('long_break_minutes','long_break_minutes',1,90),('long_break_every','long_break_every',2,12)):
                    value=settings.get('threecx_monitor.'+key,getattr(self.focus,field))
                    if type(value) is int and low<=value<=high:setattr(self.focus,field,value)
            except (ImportError,OSError,ValueError):pass
        self.focus_open = False
        self.buttons = Buttons(self)
        self.away = AwayState(bool(self.config.get("presence_url") and self.config.get("presence_token")))
        self._presence_poll_at = -3000
        self.demo_mode = self.config.get("demo") is True
        self.showcase = None
        self._showcase_saved = None
        self._showcase_stage = None
        self._showcase_signature = None
        self._showcase_received = None
        self._network_generation = 0
        level = self.config.get("eeh_brightness", 0.03)
        ring_level = self.config.get("ring_brightness", 0.15)
        if not self.demo_mode:
            try:
                import settings
                level = settings.get("threecx_monitor.eeh_brightness", level)
                ring_level = settings.get("threecx_monitor.ring_brightness", ring_level)
            except (ImportError, OSError, ValueError):
                pass
        self.controller = Controller(float(level), ring_brightness=float(ring_level))
        self.keyboard_brightness=1.0
        if not self.demo_mode:
            try:
                import settings
                saved=settings.get('threecx_monitor.keyboard_brightness',1.0)
                if type(saved) in (int,float) and 0<=saved<=1:self.keyboard_brightness=saved
            except (ImportError,OSError,ValueError):pass
        self.assets = ThemeAssetStore(self.config)
        self.christmas_art = ChristmasPhoto()
        self.clock_art = ClockAssetStore()
        self.themes = ThemeManager(self.config, self.assets.catalog_entries())
        self.clock_style = self.config.get("clock_style", "original")
        if not self.demo_mode:
            try:
                import settings
                self.themes.select(settings.get("threecx_monitor.theme", self.themes.selection))
                self.clock_style = settings.get("threecx_monitor.clock_style", self.clock_style)
            except (ImportError, OSError, ValueError):
                pass
        if self.clock_style not in CLOCKS:
            self.clock_style = "original"
        self._appearance_save_at = None
        self._appearance_preview = False
        self._sky_key, self._sky_value = None, None
        self._brightness_notice_until = 0
        self._brightness_notice_kind = "EEH"
        self._brightness_save_at = None
        self.settings_open = False
        self.settings_selected = 0
        self.menu_open = False
        self.menu_selected = 0
        self._settings_hold_started = None
        self._last_keyboard_mode = None
        self._idle_draw_page = None
        self._idle_entered_ms = 0
        self.idle_pages = IdlePages(idle_after_ms=max(0, min(86400, float(self.config.get("idle_seconds", 60)))) * 1000,
                                    rotate_ms=max(1, min(3600, float(self.config.get("rotate_seconds", 12)))) * 1000,
                                    overview_on_demand=self.config.get('overview_on_demand',True) is not False)
        self.demo_scene = 0
        self.clock_ms = 0
        self._ticks = time.ticks_ms()
        self._stopping = False
        self._last_leds = None
        self.controls = ControlQueue()
        self.state_client = StateClient()
        self.control_buttons = ControlButtons()
        self.expansions = ExpansionManager(self, self.config)
        self.matrix = MatrixDisplay(self.config, backend=getattr(self.expansions, "backend", None))
        if not self.demo_mode:
            try:
                import settings
                matrix_level = settings.get('threecx_monitor.matrix_call_brightness', self.matrix.call_brightness)
                if isinstance(matrix_level, (int, float)) and not isinstance(matrix_level, bool) and 0 <= matrix_level <= 1:
                    self.matrix.call_brightness = matrix_level
                direction = settings.get('threecx_monitor.matrix_focus_direction', self.matrix.focus_direction)
                if type(direction) is int and 0 <= direction < 4:self.matrix.focus_direction = direction
                level = settings.get('threecx_monitor.matrix_focus_brightness', self.matrix.focus_brightness)
                if isinstance(level,(int,float)) and not isinstance(level,bool) and 0 <= level <= 1:self.matrix.focus_brightness = level
            except (ImportError, OSError, ValueError):
                pass
        self.space_inputs = SpaceInputs(self, self.config, clock=lambda: self.clock_ms)
        self.notifications = NotificationInbox()
        self.notifications_open = False
        self._notification_snapshot = None
        self._notification_received = None
        self._notification_pending = None
        self._notification_until = 0
        self._notification_entered = 0
        self._notification_presented = []
        self._notification_input_mode = False
        self._demo_dnd = False
        self._demo_call = None
        self._demo_call_until = 0
        eventbus.emit(PatternDisable())
        tildagonos.set_led_power(True)
        if self.demo_mode:
            self._accept_demo()

    def _accept_demo(self):
        if self.showcase is not None:
            self._tick_showcase()
            return
        value = snapshot(SCENARIOS[self.demo_scene])
        own = value["own"]
        own["state"] = "ringing" if own["calls"] else "idle"
        own["presence"] = {"state": "dnd" if self._demo_dnd else "available",
                           "profile": "Out of office" if self._demo_dnd else "Available",
                           "confirmed": True, "age_seconds": 0}
        if self._demo_call and self.clock_ms < self._demo_call_until and not own["calls"]:
            own["calls"] = [self._demo_call]
            own["state"] = "busy"
        value["controls"] = {"enabled": True, "call": True, "dnd": True,
                             "session_id": "d" * 32,
                             "targets": [{"id": key, "label": label} for key, label in
                                         (("tb", "TB"), ("pd", "PD"), ("jh", "JH"),
                                          ("sm", "SM"), ("kz", "KZ"))]}
        if isinstance(self.config.get("demo_notifications"), list):
            value["notifications"] = self.config["demo_notifications"]
        self.controller.accept(value, self.clock_ms)

    def _keyboard_present(self):
        return self.expansions.keyboard_present or (self.demo_mode and self.config.get("demo_keyboard") is True)

    def _network_current(self, generation, controller):
        return self.showcase is None and generation == self._network_generation and controller is self.controller

    def _showcase_reset_inputs(self):
        self.buttons.clear()
        self.control_buttons = ControlButtons()
        self.expansions.pop_keys()
        self.space_inputs.close()
        self.space_inputs = SpaceInputs(self, self.config, clock=lambda: self.clock_ms)
        self._last_leds = None

    def _start_showcase(self):
        if self.showcase is not None:
            return False
        if self.controls._in_flight is not None:
            self.controls._message("FINISH CURRENT ACTION", self.clock_ms)
            return False
        # An unsent intent must never reappear when this demonstration ends.
        self.controls.pending = None
        self.menu_open = False
        fields = ("config", "controller", "themes", "demo_mode", "clock_style", "idle_pages",
                  "notifications", "controls", "settings_open", "settings_selected",
                  "_appearance_save_at", "_brightness_save_at", "_appearance_preview",
                  "_brightness_notice_until", "_brightness_notice_kind", "_settings_hold_started",
                  "_notification_snapshot", "_notification_received", "_notification_pending",
                  "_notification_until", "_notification_entered", "_notification_presented",
                  "_notification_input_mode", "notifications_open", "_idle_draw_page", "_idle_entered_ms",
                  "_sky_key", "_sky_value")
        catalog = self.themes.catalog()
        for item in catalog:
            if item.get("requires_asset"):
                item["available"] = self.assets.photo_available(item["id"])
        self._showcase_saved = {name: getattr(self, name) for name in fields}
        # Discard a C press begun in the previous input mode; its eventual
        # release must not become phone consent after leaving the tour.
        self._showcase_saved["_settings_hold_started"] = None
        # Drop the idle transport while showing sample data. An active worker
        # owns its old client until it finishes; close defers its TLS cleanup.
        self.state_client.close()
        self.state_client = StateClient()
        self._network_generation += 1
        self.showcase = Showcase(catalog, get_clock_catalog())
        keyboard = self._keyboard_present()
        self.config = showcase_config()
        self.config["demo_keyboard"] = keyboard
        self.controller = Controller(self._showcase_saved["controller"].eeh_brightness,
                                     ring_brightness=self._showcase_saved["controller"].ring_brightness)
        self.themes = ThemeManager(self.config, self.assets.catalog_entries())
        self.demo_mode = True
        self.controls = ControlQueue()
        self.idle_pages = IdlePages(idle_after_ms=0, rotate_ms=3600000)
        self._brightness_save_at = self._appearance_save_at = None
        self._appearance_preview = False
        self._brightness_notice_until = 0
        self._settings_hold_started = None
        self.settings_open = False
        self._showcase_stage = self._showcase_signature = self._showcase_received = None
        self._showcase_reset_inputs()
        self._tick_showcase()
        return True

    def _end_showcase(self):
        if self.showcase is None:
            return False
        self._network_generation += 1
        saved = self._showcase_saved
        self.showcase = None
        for name, value in saved.items():
            setattr(self, name, value)
        self._showcase_saved = None
        self._showcase_stage = self._showcase_signature = self._showcase_received = None
        self._showcase_reset_inputs()
        gc.collect()
        return True

    def _showcase_step(self, direction=1):
        if self.showcase is not None:
            self.showcase.advance(direction, self.clock_ms)
            self._tick_showcase(force=True)

    def _showcase_theme(self, direction=1):
        if self.showcase is not None:
            self.showcase.next_theme(direction, self.clock_ms)
            self._tick_showcase(force=True)

    def _showcase_seek(self, index):
        if self.showcase is not None:
            self.showcase.seek(index, self.clock_ms)
            self._tick_showcase(force=True)
            return True
        return False

    def _tick_showcase(self, force=False):
        if self.showcase is None:
            return
        stage = self.showcase.current(self.clock_ms)
        signature = (stage["index"], stage["loop"], stage["id"])
        if signature != self._showcase_signature:
            self._showcase_signature = signature
            self._showcase_received = None
            self.themes.select(stage["theme"])
            self.clock_style = stage.get("clock") or "original"
            self._sky_key, self._sky_value = None, None
            self._idle_draw_page = None
            self.notifications = NotificationInbox()
            self.notifications_open = False
            self._notification_snapshot = self._notification_received = None
            self._notification_pending = None
            self._notification_until = self._notification_entered = 0
            self._notification_presented = []
            self._notification_input_mode = False
            self.settings_open = stage.get("page") == "settings"
            self.settings_selected = 0
            self.controller.selected = stage.get("team_index", 0)
            self.controller.detail_view = bool(stage.get("detail"))
            self.controller.own_view = bool(stage.get("own_view"))
        self._showcase_stage = stage
        if stage.get("feature") == "settings":
            self.settings_selected = min(5, stage["elapsed_ms"] * 6 // self.showcase.step_ms)
        elif stage.get('feature')=='menu':
            self.menu_selected=min(5,stage['elapsed_ms']*6//self.showcase.step_ms)
        if force or self._showcase_received is None or self.clock_ms - self._showcase_received >= 400:
            self.controller.accept(showcase_snapshot(stage, self.clock_ms), self.clock_ms)
            self._showcase_received = self.clock_ms

    def _showcase_input(self, keys, edges, events):
        if any(key in keys for key in ("ESCAPE", "G", "SHIFT+D")) or "F" in edges:
            self._end_showcase()
            return
        commands = list(keys) + list(edges)
        for event in events:
            action, kind = event.get("action"), event.get("kind")
            if kind == "joystick":
                commands.append({"left": "LEFT", "right": "RIGHT", "up": "UP", "down": "DOWN", "confirm": "ENTER"}.get(action))
            elif kind == "touch" and action == "rotate":
                commands.append("RIGHT" if event.get("delta", 0) > 0 else "LEFT")
        if any(key in commands for key in ("C", "SPACE", "ENTER")):
            self.showcase.toggle_pause(self.clock_ms)
        elif any(key in commands for key in ("B", "RIGHT")):
            self._showcase_step(1)
        elif any(key in commands for key in ("E", "LEFT")):
            self._showcase_step(-1)
        elif any(key in commands for key in ("A", "UP")):
            self._showcase_theme(1)
        elif any(key in commands for key in ("D", "DOWN")):
            self._showcase_theme(-1)
        self._tick_showcase()

    def _showcase_entry(self, keys, down):
        if any(key in keys for key in ('G','SHIFT+D')):
            self._start_showcase()
            return True
        return False

    def _status_payload(self):
        value = self.controller.payload
        if not value:
            return value
        value = dict(value)
        own = dict(value.get("own") or {})
        presence = dict(own.get("presence") or {})
        age = presence.get("age_seconds")
        if isinstance(age, (int, float)) and not isinstance(age, bool):
            age += max(0, self.clock_ms - (self.controller.received_ms or 0)) / 1000
            presence["age_seconds"] = age
            if age > 5:
                presence.update(state="unknown", confirmed=False)
        own["presence"] = presence
        value["own"] = own
        return value

    def _now(self):
        ticks = time.ticks_ms()
        self.clock_ms += max(0, time.ticks_diff(ticks, self._ticks))
        self._ticks = ticks
        return self.clock_ms

    def _write_leds(self):
        if self.away.away(self._now()) and not self.demo_mode and self.showcase is None:
            frame=christmas_lights(self.clock_ms,12,min(self.config.get("away_led_brightness",.05),self.controller.ring_brightness))
            if frame!=self._last_leds:
                for index,colour in enumerate(frame):tildagonos.leds[index+1]=colour
                tildagonos.leds.write();self._last_leds=frame
            self.expansions.write_own_status((0,0,0),now_ms=self.clock_ms,heartbeat=False)
            self.expansions.write_keyboard_lights(christmas_lights(self.clock_ms,9,min(.02,self.keyboard_brightness)))
            self.matrix.christmas_lights(self.clock_ms,away=True)
            return
        weather, fresh, elapsed = self._weather(self.clock_ms)
        festive = (self.themes.resolve(self._local_weather_time(weather,elapsed),
                   photo_available=self.assets.photo_available()).get('id') == 'christmas'
                   and self.controller.live(self.clock_ms) and not self._phone_attention(self.clock_ms)
                   and not self.notifications.current(self.clock_ms) and not self.focus.active
                   and all(m.get('state')=='idle' for m in self.controller.team())
                   and self.showcase is None and not self.demo_mode)
        frame = self.controller.led_frame(self._now())
        if festive:frame = christmas_lights(self.clock_ms,12,self.controller.ring_brightness)
        custom_partner_led = partner_led(self.controller.payload, self.controller.live(self.clock_ms), self.config, self.clock_ms, self.demo_mode)
        if custom_partner_led is not None:frame = [custom_partner_led] * 12
        notification = self._notification_effect(self.clock_ms)
        focus_active=(self.focus.active and focus_quiet(self.controller.payload,self.controller.live(self.clock_ms))
                      and not notification and self.showcase is None and not self.demo_mode)
        if focus_active:frame=self.focus.led_frame(self.clock_ms,self.controller.ring_brightness)
        urgent = notification is not None and notification.get("priority") == 5
        if urgent:
            frame = [(255, 0, 0)] * 12
        elif notification and self.clock_ms - self._notification_entered < 2500:
            frame = notification_leds(notification, self.clock_ms, self.controller.ring_brightness)
        if self.showcase is not None:
            ceiling = int(255 * self.controller.ring_brightness)
            frame = [tuple(min(channel, ceiling) for channel in colour) for colour in frame]
        if frame != self._last_leds:
            for index, colour in enumerate(frame):
                tildagonos.leds[index + 1] = colour
            tildagonos.leds.write()
            self._last_leds = frame
        keyboard_frame=(christmas_lights(self.clock_ms//200*200,9,self.keyboard_brightness) if festive
                        else [tuple(int(v*self.keyboard_brightness) for v in c) for c in frame[:9]])
        self.expansions.write_keyboard_lights(keyboard_frame)
        payload, live = self._status_payload(), self.controller.live(self.clock_ms)
        partner = partner_active(payload, live, self.config, self.demo_mode)
        own_rgb = own_colour(payload, live, self.clock_ms, self.controller.eeh_brightness)
        if festive:own_rgb = christmas_lights(self.clock_ms,1,self.controller.eeh_brightness)[0]
        if custom_partner_led is not None:own_rgb = custom_partner_led
        if urgent:
            own_rgb = urgent_eeh_colour(self.clock_ms - self._notification_entered)
            partner = False
        if self.showcase is not None:
            ceiling = int(255 * self.controller.eeh_brightness)
            own_rgb = tuple(min(channel, ceiling) for channel in own_rgb)
        self.expansions.write_own_status(own_rgb, now_ms=self.clock_ms, heartbeat=partner and custom_partner_led is None)
        weather, fresh, elapsed = self._weather(self.clock_ms)
        matrix_partner = partner
        own = payload.get('own') if isinstance(payload, dict) else None
        calls = own.get('calls') if isinstance(own, dict) else None
        if isinstance(calls, (list, tuple)):
            ringing = next((call for call in calls if isinstance(call, dict)
                            and call.get('state') == 'ringing'), None)
            if ringing is not None:
                matrix_partner = live and partner_call(ringing, self.config, self.demo_mode)
        matrix_partner_call = matrix_partner
        partner_matrix = self.config.get('partner_matrix','heart')
        if partner_matrix != 'heart':matrix_partner = False
        if live and isinstance(calls, list) and any(isinstance(call, dict) and call.get('state') in ('connected','hold','held','busy') for call in calls):
            payload=dict(payload)
            own=dict(own)
            own['calls']=[dict(call,elapsed_seconds=self.controller.call_elapsed(call,self.clock_ms))
                          if isinstance(call,dict) else call for call in calls]
            payload['own']=own
        candidate=self.notifications.current(self.clock_ms)
        active_own=bool(isinstance(calls,list) and any(isinstance(call,dict) and call.get('state') in ('ringing','dialing','connected','hold','held','busy') for call in calls))
        if (candidate and not self._phone_clock_role() and not self.controller.priority_call_active(self.clock_ms)
                and (candidate.get('priority')==5 or (live and not active_own))):
            payload=dict(payload)
            payload['_matrix_notification']=candidate
        if matrix_partner_call and partner_matrix == 'off' and not urgent:
            self.matrix.blank(self.clock_ms)
        elif festive:
            self.matrix.christmas_lights(self.clock_ms)
        elif focus_active:
            self.matrix.focus_rain(self.focus.progress(self.clock_ms),self.clock_ms,self.focus.paused_at is not None)
        else:
            self.matrix.update(payload, live, self.clock_ms, page=self.idle_pages.page(self.clock_ms),
                               partner=matrix_partner, weather_fresh=fresh)

    def _adjust_eeh_brightness(self, direction):
        self.config["eeh_brightness"] = self.controller.adjust_brightness(direction)
        self._brightness_notice_kind = "EEH"
        self._brightness_notice_until = self.clock_ms + 1100
        if not self.demo_mode:
            self._brightness_save_at = self.clock_ms + 1000

    def _adjust_ring_brightness(self, direction):
        self.config["ring_brightness"] = self.controller.adjust_ring_brightness(direction)
        self._brightness_notice_kind = "RING"
        self._brightness_notice_until = self.clock_ms + 1100
        if not self.demo_mode:
            self._brightness_save_at = self.clock_ms + 1000

    def _save_eeh_brightness(self):
        if self.showcase is not None:
            return
        if self._brightness_save_at is None:
            return
        try:
            import settings
            settings.set("threecx_monitor.eeh_brightness", self.controller.eeh_brightness)
            settings.set("threecx_monitor.ring_brightness", self.controller.ring_brightness)
            settings.set("threecx_monitor.keyboard_brightness",self.keyboard_brightness)
            settings.set('threecx_monitor.matrix_call_brightness', self.matrix.call_brightness)
            settings.set('threecx_monitor.matrix_focus_direction', self.matrix.focus_direction)
            settings.set('threecx_monitor.matrix_focus_brightness', self.matrix.focus_brightness)
            settings.save()
        except (ImportError, OSError, ValueError):
            pass
        self._brightness_save_at = None

    def _open_settings(self):
        self.idle_pages.touch(self.clock_ms)
        self.settings_open = True
        self.settings_selected = 0
        self._brightness_notice_until = 0

    def _save_appearance(self):
        if self.showcase is not None:
            return
        if self._appearance_save_at is None:
            return
        try:
            import settings
            settings.set("threecx_monitor.theme", self.themes.selection)
            settings.set("threecx_monitor.clock_style", self.clock_style)
            settings.save()
        except (ImportError, OSError, ValueError):
            pass
        self._appearance_save_at = None

    def _adjust_appearance(self, direction):
        if self.settings_selected == 2:
            choices = ["auto"] + [item["id"] for item in self.themes.catalog()]
            current = self.themes.selection
            self.themes.select(choices[(choices.index(current) + direction) % len(choices)])
        else:
            self.clock_style = CLOCKS[(CLOCKS.index(self.clock_style) + direction) % len(CLOCKS)]
            self.config["clock_style"] = self.clock_style
        self._appearance_preview = True
        self._idle_draw_page = None
        if not self.demo_mode:
            self._appearance_save_at = self.clock_ms + 1000

    def _settings_key(self, key):
        if self.settings_selected == 5 and key in ("ENTER", "C"):
            self._start_showcase()
        elif key in ("S", "ESCAPE", "ENTER", "SPACE", "C", "F"):
            self.settings_open = False
            self._save_eeh_brightness()
            self._save_appearance()
            if self._appearance_preview:
                self.controller.detail_view = self.controller.own_view = False
                self.idle_pages.preview(self.clock_ms)
                self._appearance_preview = False
        elif key in ("UP", "A"):
            self.settings_selected = (self.settings_selected - 1) % 8
        elif key in ("DOWN", "D"):
            self.settings_selected = (self.settings_selected + 1) % 8
        elif key in ("LEFT", "E", "RIGHT", "B"):
            direction = 1 if key in ("RIGHT", "B") else -1
            if self.settings_selected == 0:
                self._adjust_ring_brightness(direction)
            elif self.settings_selected == 1:
                self._adjust_eeh_brightness(direction)
            elif self.settings_selected < 4:
                self._adjust_appearance(direction)
            elif self.settings_selected == 4 and self.showcase is None:
                self.matrix.call_brightness = max(0, min(1, round(self.matrix.call_brightness + direction * .05, 2)))
                if not self.demo_mode:
                    self._brightness_save_at = self.clock_ms + 1000
            elif self.settings_selected in (6,7) and self.showcase is None:
                if self.settings_selected == 6:self.matrix.focus_direction=(self.matrix.focus_direction+direction)%4
                else:self.matrix.focus_brightness=max(0,min(1,round(self.matrix.focus_brightness+direction*.05,2)))
                self.matrix._focus_due=0
                if not self.demo_mode:self._brightness_save_at=self.clock_ms+1000

    async def _network_yield(self):
        # The separate foreground loop keeps rendering and animating the LEDs.
        await asyncio.sleep(0)

    async def background_task(self):
        matrix_task = asyncio.create_task(self._matrix_worker())
        try:
            await self._background_task()
        finally:
            # Firmware cancellation/crash paths bypass the user's _stop hook.
            # StateClient defers native TLS disposal if its worker is active.
            self.state_client.close()
            self.matrix.close()
            self.space_inputs.close()
            matrix_task.cancel()
            try:
                await matrix_task
            except asyncio.CancelledError:
                pass

    async def _matrix_worker(self):
        while not self._stopping:
            await self.matrix.flush()
            await asyncio.sleep(.05)

    async def _background_task(self):
        base_config = self._showcase_saved["config"] if self.showcase is not None else self.config
        base_demo = self._showcase_saved["demo_mode"] if self.showcase is not None else self.demo_mode
        base_controller = self._showcase_saved["controller"] if self.showcase is not None else self.controller
        if base_demo:
            while not self._stopping:
                self._now()
                self._accept_demo()
                await asyncio.sleep(0.5)
            return
        url = str(base_config.get("bridge_url") or "").rstrip("/")
        token = str(base_config.get("token") or "")
        control_token = str(base_config.get("control_token") or "")
        notify_token = str(base_config.get("notify_token") or "")
        presence_url = str(base_config.get("presence_url") or "")
        presence_token = str(base_config.get("presence_token") or "")
        if not url.startswith(("http://", "https://")) or "?" in url or "#" in url or "@" in url:
            base_controller.failed("SET BRIDGE URL")
            return
        if not token or "\r" in token or "\n" in token:
            base_controller.failed("SET BRIDGE TOKEN")
            return
        import wifi
        import async_helpers
        clock_sync = ClockSync()
        wifi_tuned = False
        ca_file = str(base_config.get("ca_file") or "ca.der")
        if not ca_file.startswith("/"):
            ca_file = __file__.replace("\\", "/").rsplit("/", 1)[0] + "/" + ca_file
        interval = max(0.5, min(5.0, float(base_config.get("poll_seconds", 0.75))))
        while not self._stopping:
            if self.showcase is not None:
                await asyncio.sleep(.1)
                continue
            generation, target, queue = self._network_generation, self.controller, self.controls
            round_started=self._now()
            try:
                if not wifi.status():
                    wifi_tuned = False
                    clock_sync.disconnected()
                    target.failed("CONNECTING WI-FI")
                    wifi.connect()
                    if not await wifi.async_wait(10):
                        if self._network_current(generation, target):
                            target.failed("WI-FI DISCONNECTED")
                        await asyncio.sleep(3)
                        continue
                if not self._network_current(generation, target):
                    continue
                if not wifi_tuned:
                    # Reduce modem-sleep latency for live call status. Older
                    # firmware may not expose this optional network setting.
                    try:
                        import network
                        station = network.WLAN(network.STA_IF)
                        station.config(pm=network.WLAN.PM_NONE)
                    except (ImportError, AttributeError, ValueError, OSError):
                        pass
                    wifi_tuned = True
                if clock_sync.due(self._now()):
                    if not clock_valid():
                        target.failed("SYNCING CLOCK")
                    synced = await async_helpers.unblock(sync_clock, self._network_yield)
                    clock_sync.attempted(self._now(), synced)
                    if not self._network_current(generation, target):
                        continue
                if not clock_valid():
                    target.failed("CLOCK SYNC FAILED")
                    await asyncio.sleep(3)
                    continue
                if presence_url and presence_token and self._now()-self._presence_poll_at>=3000:
                    self._presence_poll_at=self._now()
                    try:
                        presence_value=await async_helpers.unblock(get_json,self._network_yield,presence_url,presence_token,ca_file,1.5)
                        if self._network_current(generation,target):self.away.accept(presence_value,self._now())
                    except Exception:
                        pass

                intent = queue.take()
                if intent:
                    try:
                        sender = send_notification_test if intent.get("action") == "notify" else send_control
                        send_token = notify_token if intent.get("action") == "notify" else control_token
                        result = await async_helpers.unblock(sender, self._network_yield,
                                                            url, send_token, intent, ca_file)
                        if self._network_current(generation, target):
                            queue.finish(result, self._now())
                    except Exception:
                        if self._network_current(generation, target):
                            queue.fail_unknown(self._now())
                if not self._network_current(generation, target):
                    continue
                value = await async_helpers.unblock(fetch_snapshot, self._network_yield, url, token, ca_file, self.state_client)
                if not control_token or control_token == token:
                    value.setdefault("controls", {})["enabled"] = False
                if self._network_current(generation, target):
                    target.accept(value, self._now())
                    if self._now()-self._report_at>=10000:
                        self._report_at=self._now();self._report_seq+=1
                        report=self._device_report()
                        try:await async_helpers.unblock(post_json,self._network_yield,url.rstrip('/')+'/v1/state',token,report,ca_file,2)
                        except Exception:pass
            except (ClockError, TLSError, HTTPError) as error:
                # These exception messages are fixed app text or HTTP status only.
                if self._network_current(generation, target):
                    target.failed(str(error))
            except Exception:
                # Do not log credentials, caller IDs, URLs, or raw response data.
                if self._network_current(generation, target):
                    target.failed("BRIDGE UNREACHABLE")
            await asyncio.sleep(max(.05,interval-(self._now()-round_started)/1000))

    def _stop(self):
        if self.showcase is not None:
            self._end_showcase()
        self._stopping = True
        self.state_client.close()
        self._save_eeh_brightness()
        self._save_appearance()
        self.matrix.close()
        self.space_inputs.close()
        self.expansions.close()
        for index in range(1, 13):
            tildagonos.leds[index] = (0, 0, 0)
        tildagonos.leds.write()
        self.terminate(restore_pattern=True)

    def _confirm(self):
        if self.demo_mode:
            self.demo_scene = (self.demo_scene + 1) % len(SCENARIOS)
            self.controller.detail_view = False
            self.controller.own_view = False
            self._accept_demo()
        elif self.controller.own_view:
            self.controls.queue_dnd(self._status_payload(), self.controller.live(self.clock_ms), self.clock_ms)
        elif self.controller.detail_view:
            self.controller.detail_view = False
        else:
            self.controller.own_view = True

    def _physical_control(self, key):
        payload, live = self._status_payload(), self.controller.live(self.clock_ms)
        if key == 'A':
            self._open_menu()
        else:
            target = SPEED_DIAL_KEYS.get(key)
            if target:
                self.controls.queue_call(payload, live, target, self.clock_ms)

    def _open_menu(self):
        self.focus_open = False
        self.menu_open = True
        self.menu_selected = 0
        self.controller.own_view = self.controller.detail_view = False
        self._settings_hold_started = None
        self.control_buttons = ControlButtons()
        self.idle_pages.touch(self.clock_ms, manual=True)

    def _close_menu(self):
        self.menu_open = False
        self.control_buttons = ControlButtons()

    def _toggle_panel(self, was_idle):
        self.controller.own_view = self.controller.detail_view = False
        if was_idle:
            self.idle_pages.touch(self.clock_ms, manual=True)
        else:
            self.idle_pages.close_overview(self.clock_ms)

    def _menu_key(self, key):
        if key in ('A','ESCAPE','CANCEL','SPACE'):
            self._close_menu()
            if key == 'SPACE':self.idle_pages.close_overview(self.clock_ms)
            return
        if self.controller.alert(self.clock_ms):return
        if key in ('F','UP','LEFT'):
            self.menu_selected=(self.menu_selected-1)%7
        elif key in ('B','DOWN','RIGHT'):
            self.menu_selected=(self.menu_selected+1)%7
        elif key in ('C','ENTER','CONFIRM'):
            selected=self.menu_selected
            self._close_menu()
            if selected==0:self.idle_pages.touch(self.clock_ms,manual=True)
            elif selected==1:self.controls.queue_dnd(self._status_payload(),self.controller.live(self.clock_ms),self.clock_ms)
            elif selected==2:self._open_notifications()
            elif selected==3:self._open_settings()
            elif selected==4:self._start_showcase()
            elif selected==5:self.focus_open=True
            else:self._stop()

    def _focus_key(self,key):
        if key in ('A','P','ESCAPE','CANCEL'):
            self.focus_open=False
            self.idle_pages.close_overview(self.clock_ms)
        elif key in ('C','ENTER','SPACE','CONFIRM'):self.focus.toggle(self.clock_ms)
        elif key in ('D','BACKSPACE'):self.focus.reset()
        elif key in ('F','LEFT','DOWN'):self.focus.adjust(-1)
        elif key in ('B','RIGHT','UP'):self.focus.adjust(1)

    def _phone_attention(self, now):
        """Notifications and new sensors never obscure uncertain/active calls."""
        if not self.controller.live(now) or self.controller.alert(now):
            return True
        payload = self.controller.payload or {}
        own = payload.get("own") or {}
        if own.get("state") != "idle":
            return True
        calls = own.get("calls")
        if calls and (not isinstance(calls, list) or any(not isinstance(call, dict)
                or call.get("state") not in ("ended", "completed", "disconnected", "failed", "rejected",
                                             "cancelled", "canceled", "terminated") for call in calls)):
            return True
        for member in payload.get("team") or []:
            if member.get("state") in ("ringing", "dialing"):
                return True
            calls = member.get("calls")
            if calls and (not isinstance(calls, list) or any(not isinstance(call, dict)
                    or call.get("state") in (None, "unknown", "ringing", "dialing") for call in calls)):
                return True
        return False

    def _device_report(self):
        return {'device':'spaceagon','boot':self._remote_boot,'seq':self._report_seq,'version':'0.28.5',
                'ack':self._remote_ack,'settings':{
                'keyboard_brightness':round(self.keyboard_brightness*100),'ring_brightness':round(self.controller.ring_brightness*100), 'eeh_brightness':round(self.controller.eeh_brightness*100),
                'matrix_brightness':round(self.matrix.call_brightness*100),'focus_brightness':round(self.matrix.focus_brightness*100),
                'focus_direction':self.matrix.focus_direction,'theme':self.themes.selection,'clock':self.clock_style,
                'focus_minutes':self.focus.minutes,'break_minutes':self.focus.break_minutes,'long_break_minutes':self.focus.long_break_minutes,
                'long_break_every':self.focus.long_break_every,'focus_phase':self.focus.phase,'focus_paused':self.focus.paused_at is not None,
                'focus_remaining':self.focus.remaining(self.clock_ms),'frame_counter':self._frame_counter,
                'partner_revision':self.config.get('_partner_revision',-1)}}

    def _observe_remote_controls(self,payload,now):
        if self.demo_mode or self.showcase is not None or not self.controller.live(now):return
        observe_profile(self.config,payload)
        command=((payload or {}).get('device_commands') or {}).get('spaceagon')
        if not isinstance(command,dict) or not command.get('id') or command['id']==getattr(self,'_remote_command_id',None):return
        self._remote_command_id=command['id']
        self._remote_ack={'id':command['id'],'status':'applied'}
        action,value=command.get('action'),command.get('value')
        if action in ('keyboard_brightness','ring_brightness','eeh_brightness','matrix_brightness','focus_brightness') and type(value) is int and 0<=value<=100:
            if action=='keyboard_brightness':self.keyboard_brightness=value/100
            elif action=='ring_brightness':self.controller.ring_brightness=value/100
            elif action=='eeh_brightness':self.controller.eeh_brightness=value/100
            elif action=='focus_brightness':self.matrix.focus_brightness=value/100
            else:self.matrix.call_brightness=value/100
            self._brightness_save_at=now+1000
        elif action=='focus_direction' and type(value) is int and 0<=value<4:
            self.matrix.focus_direction=value;self.matrix._focus_due=0;self._brightness_save_at=now+1000
        elif action=='theme' and value in ['auto']+[t['id'] for t in self.themes.catalog()]:
            self.themes.select(value);self._appearance_save_at=now+1000
        elif action=='clock' and value in CLOCKS:
            self.clock_style=value;self.config['clock_style']=value;self._appearance_save_at=now+1000
        elif action=='focus_start':
            if not self.focus.active or self.focus.paused_at is not None:self.focus.toggle(now)
            self.focus_open=True
        elif action=='focus_pause':
            if self.focus.active and self.focus.paused_at is None:self.focus.toggle(now)
        elif action=='focus_reset':self.focus.reset()
        elif action in ('focus_minutes','break_minutes','long_break_minutes','long_break_every'):
            field,low,high={'focus_minutes':('minutes',5,90),'break_minutes':('break_minutes',1,60),'long_break_minutes':('long_break_minutes',1,90),'long_break_every':('long_break_every',2,12)}[action]
            if type(value) is not int or not low<=value<=high:self._remote_ack['status']='rejected';return
            setattr(self.focus,field,value)
            try:
                import settings
                settings.set('threecx_monitor.'+action,value);settings.save()
            except (ImportError,OSError,ValueError):self._remote_ack['status']='rejected'
        else:self._remote_ack['status']='rejected'

    def _observe_notifications(self, now):
        payload = self.controller.payload
        if (payload is not self._notification_snapshot
                or self.controller.received_ms != self._notification_received):
            self._notification_snapshot = payload
            self._notification_received = self.controller.received_ms
            if isinstance(payload, dict) and "notifications" in payload:
                entries = payload["notifications"]
                if isinstance(entries, list):
                    elapsed = max(0, now - (self.controller.received_ms or 0)) / 1000
                    entries = [dict(item, age_seconds=item["age_seconds"] + elapsed)
                               if isinstance(item, dict) and isinstance(item.get("age_seconds"), (int, float))
                               and not isinstance(item["age_seconds"], bool) else item for item in entries[:16]]
                self.notifications.observe(entries, now)
            current = self.notifications.current(now)
            if current and current["id"] not in self._notification_presented:
                self._notification_pending = current["id"]
        self.notifications.current(now)

    def _phone_clock_role(self):
        return self.config.get("device_role") == "phone_clock" and self.showcase is None

    def _visible_notification(self, now):
        if self._phone_clock_role():
            return None
        return self._notification_effect(now)

    def _notification_effect(self, now):
        self._observe_notifications(now)
        current = self.notifications.current(now)
        urgent = current is not None and current.get("priority") == 5
        priority_call = self.controller.priority_call_active(now)
        alert = self.controller.alert(now)
        priority_call = priority_call or bool(alert and alert.get("priority"))
        if ((priority_call if urgent else self._phone_attention(now)) or self.settings_open or self.menu_open or self.controls.is_busy
                or now < self.controls.message_until or now < self._brightness_notice_until):
            return None
        if current and self._notification_pending == current["id"]:
            self._notification_until = now + 10000
            self._notification_entered = now
            self._notification_presented.append(current["id"])
            self._notification_presented = self._notification_presented[-64:]
            self._notification_pending = None
        if urgent or self.notifications_open or now < self._notification_until:
            return current
        return None

    def _open_notifications(self):
        if self._phone_clock_role():
            key = self.config.get("notify_token") or ""
            configured = (not self.demo_mode and isinstance(key, str) and len(key) >= 24
                          and not any(ch.isspace() for ch in key)
                          and key not in (self.config.get("token"), self.config.get("control_token")))
            if self.controls.queue_notification_test(configured, self.clock_ms):
                self.idle_pages.close_overview(self.clock_ms)
            return
        self._observe_notifications(self.clock_ms)
        self.notifications_open = True
        self._notification_entered = self.clock_ms
        self._settings_hold_started = None
        self.idle_pages.touch(self.clock_ms)

    def _notification_key(self, key):
        """Modal display navigation: never invoke phone confirmation here."""
        visible = self._visible_notification(self.clock_ms)
        urgent = visible is not None and visible.get("priority") == 5
        if key in ("ESCAPE", "SPACE", "F", "CANCEL"):
            self.notifications_open = False
            self._notification_until = 0
            self._notification_pending = None
        elif urgent or not self._phone_attention(self.clock_ms):
            if urgent and key not in ("ENTER", "CONFIRM", "C"):
                return
            if key in ("RIGHT", "DOWN", "B"):
                self.notifications.next(1, self.clock_ms)
                self._notification_entered = self.clock_ms
            elif key in ("LEFT", "UP", "E"):
                self.notifications.next(-1, self.clock_ms)
                self._notification_entered = self.clock_ms
            elif key in ("ENTER", "CONFIRM", "C"):
                self.notifications.dismiss(self.clock_ms)
                self._notification_entered = self.clock_ms
                self._notification_until = self.clock_ms + 10000 if self.notifications.count else 0
        self.idle_pages.touch(self.clock_ms)

    def _space_navigation(self, events, was_idle):
        """Canonical Spaceagon sensors only navigate; they are never consent."""
        for event in events:
            kind, action = event.get("kind"), event.get("action")
            if self.settings_open:
                if kind == "joystick":
                    key = {"up": "UP", "down": "DOWN", "left": "LEFT", "right": "RIGHT",
                           "confirm": "ENTER"}.get(action)
                    if key:
                        self._settings_key(key)
                self.idle_pages.touch(self.clock_ms, manual=True)
                continue
            visible = self._visible_notification(self.clock_ms)
            if self.notifications_open or visible:
                key = {"left": "LEFT", "up": "UP", "right": "RIGHT", "down": "DOWN",
                       "confirm": "CONFIRM", "cancel": "CANCEL"}.get(action)
                if kind == "touch" and action == "rotate":
                    key = "RIGHT" if event.get("delta", 0) > 0 else "LEFT"
                if key:
                    self._notification_key(key)
                continue
            if self._phone_attention(self.clock_ms):
                self.idle_pages.touch(self.clock_ms)
                continue
            direction = 0
            if kind == "joystick":
                direction = 1 if action in ("right", "down") else -1 if action in ("left", "up") else 0
                if action == "confirm":
                    self.controller.own_view = False
                    self.controller.detail_view = False if was_idle else not self.controller.detail_view
            elif kind == "touch" and action == "rotate":
                direction = 1 if event.get("delta", 0) > 0 else -1
            elif kind == "touch" and action == "select":
                pad = event.get("pad")
                team = self.controller.page_team()
                if type(pad) is int and 1 <= pad <= 12 and team:
                    target = self.controller.page() * 12 + min(len(team) - 1, (pad - 1) * len(team) // 12)
                    self.controller.select(target - self.controller.selected)
            elif kind == "proximity" and action == "focus":
                direction = 1 if event.get("side") == "right" else -1
            if direction and was_idle:
                self.idle_pages.next(direction, self.clock_ms)
            else:
                if direction:
                    self.controller.select(direction)
                self.idle_pages.touch(self.clock_ms, manual=True)

    def _run_demo_control(self):
        intent = self.controls.take()
        if not intent:
            return
        if intent["action"] == "dnd":
            self._demo_dnd = intent["enabled"]
        else:
            target = intent["target"].upper()
            self._demo_call = {"id": "demo-dial", "state": "ringing", "direction": "outbound",
                               "peer_name": target, "peer_initials": target,
                               "peer_number": "DEMO", "kind": "external" if target == "KZ" else "internal", "priority": target == "KZ"}
            self._demo_call_until = self.clock_ms + 3500
            self.controller.own_view = True
        self.controls.finish({"status": "demo"}, self.clock_ms)
        self._accept_demo()

    def _clock_frame_due(self, now):
        # Only idle clocks are rate limited. Call/UI updates remain immediate.
        clock_page = self.idle_pages.page(now) == 'clock'
        fallback = (self._phone_clock_role() and not self.controller.live(now)
                    and self.controller.payload is not None and not self.controller.held_team(now))
        if (not (clock_page or fallback) or self.settings_open or self.menu_open
                or self.focus_open or self.showcase is not None or self.demo_mode
                or self.away.away(now) or self.away.welcoming(now)
                or (not fallback and self._phone_attention(now)) or self._visible_notification(now)
                or self.notifications_open or self.controls.is_busy
                or now < self.controls.message_until or now < self._brightness_notice_until):
            self._clock_render_key = None
            return True
        key = (now//1000, self.clock_style, self.idle_pages.page(now))
        if key == getattr(self, '_clock_render_key', None):return False
        self._clock_render_key = key
        return True

    async def run(self, render_update):
        # Keep the normal input/LED update loop running between clock frames.
        previous = time.ticks_ms()
        while True:
            current = time.ticks_ms()
            updated = self.update(time.ticks_diff(current, previous))
            previous = current
            if updated is not False and self._clock_frame_due(self._now()):
                await render_update()
            else:
                await asyncio.sleep(.05)

    def update(self, delta):
        if self._stopping:
            return False
        self._now()
        self.focus.tick(self.clock_ms)
        self._observe_remote_controls(self.controller.payload,self.clock_ms)
        if self._brightness_save_at is not None and self.clock_ms >= self._brightness_save_at:
            self._save_eeh_brightness()
        if self._appearance_save_at is not None and self.clock_ms >= self._appearance_save_at:
            self._save_appearance()
        self.expansions.refresh(self.clock_ms)
        self.space_inputs.update()
        space_events = self.space_inputs.pop()
        keyboard = self._keyboard_present()
        if self.showcase is not None:
            down = {key for key, button in FRONTBOARD_BUTTON_TYPES.items() if self.buttons.get(button)}
            edges = self.control_buttons.physical_edges(down, keyboard, self.clock_ms)
            self._showcase_input(self.expansions.pop_keys(), edges, space_events)
            self._write_leds()
            return True
        notification_mode = bool(self.notifications_open or self._visible_notification(self.clock_ms))
        if notification_mode != self._notification_input_mode:
            # A button held across a popup boundary must be released before
            # its meaning can change back to a telephone control.
            self.control_buttons = ControlButtons()
            self._notification_input_mode = notification_mode
        if keyboard != self._last_keyboard_mode:
            self._settings_hold_started = None
            self._last_keyboard_mode = keyboard
        down = {key for key, button in FRONTBOARD_BUTTON_TYPES.items() if self.buttons.get(button)}
        edges = self.control_buttons.physical_edges(down, keyboard, self.clock_ms)
        keys = self.expansions.pop_keys()
        if self.away.away(self.clock_ms) and not self.demo_mode and self.showcase is None:
            self.menu_open=self.settings_open=False
            self.controller.detail_view=self.controller.own_view=False
            self._write_leds()
            return True
        if self._showcase_entry(keys, down):
            self._write_leds()
            return True
        self._observe_idle(self.clock_ms)
        was_idle = self.idle_pages.active(self.clock_ms)
        if edges or any(key not in ("LEFT", "RIGHT") or not was_idle for key in keys):
            self.idle_pages.touch(self.clock_ms, manual=True)
        if self.settings_open:
            self._space_navigation(space_events, was_idle)
            for key in edges + keys:
                self._settings_key(key)
            self._settings_hold_started = None
            self._write_leds()
            return True
        if self.menu_open:
            for key in edges + keys:
                self._menu_key(key)
                if not self.menu_open:break
            for event in space_events:
                if not self.menu_open:break
                if event.get('kind')=='joystick':
                    if event.get('action')=='confirm' and self.menu_selected==1:
                        continue  # Sensors navigate; explicit keys consent to PBX actions.
                    self._menu_key({'up':'UP','down':'DOWN','left':'LEFT','right':'RIGHT','confirm':'ENTER','cancel':'CANCEL'}.get(event.get('action')))
            if self._stopping:return False
            self._write_leds()
            return True
        if self.focus_open and focus_quiet(self.controller.payload,self.controller.live(self.clock_ms)):
            for key in edges+keys:self._focus_key(key)
            self._write_leds()
            return True
        if keyboard:
            # Open settings before processing any other keys in the same frame.
            # Physical speed-dials are suppressed for this whole frame.
            if any(key in keys for key in ("S", "T", "K")):
                self._open_settings()
                self.notifications_open = False
                self._notification_until = 0
                self.settings_selected = 2 if "T" in keys else 3 if "K" in keys else 0
                self._write_leds()
                return True
            if "N" in keys:
                self._open_notifications()
                self._write_leds()
                return True
            if "P" in keys:
                self.focus_open=True
                self._write_leds()
                return True
        if 'A' in edges or 'A' in keys:
            self._open_menu()
            self._write_leds()
            return True
        notification = self._visible_notification(self.clock_ms)
        if self.notifications_open or notification:
            self._settings_hold_started = None
            self._space_navigation(space_events, was_idle)
            for key in keys + edges:
                self._notification_key(key)
            self._write_leds()
            return True
        if space_events:
            self._space_navigation(space_events, was_idle)
            self._write_leds()
            return True
        if (was_idle and self.idle_pages.overview_on_demand
                and (edges or any(key not in ('LEFT','RIGHT','UP','DOWN','ESCAPE') for key in keys))):
            # Waking the hidden dial panel must never also place a call.
            self.controller.own_view = self.controller.detail_view = False
            self._settings_hold_started = None
            self._write_leds()
            return True
        if keyboard:
            for key in keys:
                if key == "ESCAPE":
                    self._stop()
                    return False
                if key == "RIGHT":
                    if was_idle:
                        self.idle_pages.next(1, self.clock_ms)
                    else:
                        self.controller.select(1)
                elif key == "LEFT":
                    if was_idle:
                        self.idle_pages.next(-1, self.clock_ms)
                    else:
                        self.controller.select(-1)
                elif key == "UP":
                    self._adjust_eeh_brightness(1)
                elif key == "DOWN":
                    self._adjust_eeh_brightness(-1)
                elif key == "SPACE":
                    self._toggle_panel(was_idle)
                elif key in SPEED_DIAL_KEYS:
                    self._physical_control(key)
                elif key == "ENTER" and self.demo_mode:
                    self._confirm()
            for key in edges:
                self._physical_control(key)
            if self.demo_mode:
                self._run_demo_control()
            self._write_leds()
            return True
        for key in edges:self._physical_control(key)
        if self.demo_mode:self._run_demo_control()
        self._write_leds()
        return True

    def _text(self, ctx, text, y, size=22, width=210, colour=(1, 1, 1), x=0, minimum_size=None):
        text = str(text or "")
        ctx.font_size = size
        while minimum_size is not None and size > minimum_size and ctx.text_width(text) > width:
            size -= 1
            ctx.font_size = size
        while text and ctx.text_width(text) > width:
            text = text[:-1]
        ctx.rgb(*colour).move_to(x, y).text(text)

    def _draw_number(self, ctx, number, y=35, size=28, width=206, max_lines=2):
        value = str(number or "Withheld").strip()
        if value.lower().startswith("tel:"):
            value = value[4:]
        if value and all(c in "+0123456789 ()-./" for c in value):
            value = ("+" if value.startswith("+") else "") + "".join(c for c in value if c.isdigit())
        # Numbers are never sent through _text's label truncation. Balance
        # complete chunks across lines and shrink only if the full value needs it.
        chosen, lines = size, [value]
        for candidate in range(size, 17, -1):
            ctx.font_size = candidate
            for count in range(1, max_lines + 1):
                span = (len(value) + count - 1) // count
                chunks = [value[start:start + span] for start in range(0, len(value), span)] if span else [""]
                if all(ctx.text_width(chunk) <= width for chunk in chunks):
                    chosen, lines = candidate, chunks
                    break
            else:
                continue
            break
        else:
            # The bridge bounds a number at40 characters. At18px this can need
            # additional lines; retaining every digit takes priority over labels.
            chosen, lines, chunk = 18, [], ""
            ctx.font_size = chosen
            for character in value:
                if chunk and ctx.text_width(chunk + character) > width:
                    lines.append(chunk)
                    chunk = ""
                chunk += character
            lines.append(chunk)
        step = chosen + 3
        first_y = y - (len(lines) - 1) * step / 2
        ctx.font_size = chosen
        for index, line in enumerate(lines):
            ctx.rgb(1, 1, 1).move_to(0, first_y + index * step).text(line)
        return len(lines)

    @staticmethod
    def _named_peer(call):
        peer = str(call.get("peer_name") or "").strip()
        if peer.lower() in ("unknown", "unknown caller", "anonymous", "withheld", "private", "private number", "unavailable", "external", "incoming call", "outgoing call"):
            return ""
        return peer if any(c.isalpha() for c in str(peer)) else ""

    def draw(self, ctx):
        self._frame_counter+=1
        now = self._now()
        self._tick_showcase()
        self._observe_idle(now)
        ctx.save()
        ctx.text_align = ctx.CENTER
        ctx.text_baseline = ctx.MIDDLE
        if self.away.away(now) and not self.demo_mode and self.showcase is None:
            draw_lock(ctx,self.away.label(now))
            ctx.restore()
            return
        if self.showcase is not None and self._showcase_stage.get("page") == "intro":
            self._draw_showcase_intro(ctx, now)
            self._draw_showcase_footer(ctx)
            ctx.restore()
            return
        if self.showcase is not None and self._showcase_stage.get('feature')=='menu':
            backdrop(ctx,now,(0,145,25))
            self._draw_menu(ctx)
            self._draw_showcase_footer(ctx)
            ctx.restore()
            return
        demo = self.demo_mode or bool(self.controller.payload and self.controller.payload.get("demo"))
        live = self.controller.live(now)
        own_rgb = own_colour(self._status_payload(), live, now, 1.0)
        alert = self.controller.alert(now)
        notification = self._visible_notification(now)
        own_call = self.controller.own_call(now)
        if self.away.welcoming(now) and not self.demo_mode and self.showcase is None:
            if not alert and not own_call and not notification and not self.settings_open and not self.menu_open:
                weather,fresh,elapsed=self._weather(now)
                theme=self.themes.resolve(self._local_weather_time(weather,elapsed),photo_available=self.assets.photo_available())
                draw_welcome(ctx,now,theme,self.clock_style)
                ctx.restore()
                return
            self.away.welcome_until=0
        empty_inbox = (self.notifications_open and not self._phone_attention(now)
                       and not self.settings_open and not self.controls.is_busy
                       and now >= self.controls.message_until and now >= self._brightness_notice_until)
        if notification or empty_inbox:
            self._idle_draw_page = None
            if notification:
                weather, fresh, elapsed = self._weather(now)
                local = self._local_weather_time(weather, elapsed)
                theme = self.themes.resolve(local, photo_available=self.assets.photo_available())
                draw_notification(ctx, notification, now, self._notification_entered, theme["id"])
            else:
                backdrop(ctx, now, own_rgb)
                self._text(ctx, "INBOX", -20, 32)
                self._text(ctx, "No notifications", 20, 24)
                self._text(ctx, "F: BACK", 68, 18)
            if demo and self.showcase is None:
                self._text(ctx, "DEMO", -111, 9, 40, (.55, .70, .75))
            self._draw_showcase_footer(ctx)
            ctx.restore()
            return
        held_team = self.controller.held_team(now)
        clock_fallback=(self._phone_clock_role() and not live and not held_team and self.controller.payload is not None and clock_valid())
        if (self.focus_open and focus_quiet(self.controller.payload,live) and not notification
                and not self.menu_open and not self.settings_open and self.showcase is None):
            draw_focus(ctx,self.focus,now)
            ctx.restore()
            return
        graphical_idle = ((clock_fallback or (live and self.idle_pages.active(now))) and not self.settings_open and not self.menu_open
                          and not alert and not own_call and now >= self._brightness_notice_until
                          and now >= self.controls.message_until)
        if not graphical_idle:
            self._idle_draw_page = None
            decorated_call = dict(alert, _colour=call_colour(alert)) if alert else None
            backdrop(ctx, now, own_rgb, decorated_call, offline=not live)
        if self.settings_open and not alert:
            self._draw_settings(ctx)
        elif self.menu_open and not alert:
            self._draw_menu(ctx)
        elif clock_fallback:
            self._draw_idle(ctx,now)
            if (not self.controller.payload.get("connected") or self.controller.source_age_ms+max(0,now-(self.controller.received_ms or 0))>=15000):
                ctx.rgb(.02,.03,.05).round_rectangle(-50,-114,100,12,4).fill()
                self._text(ctx,"CALL DATA OFFLINE",-108,8,95,(.7,.5,.18))
        elif held_team:
            self._draw_team_overview(ctx)
            self._text(ctx, "RECONNECTING", -88, 9, 100, (.8,.65,.3))
        elif not self.controller.live(now):
            self._text(ctx, "OFFLINE", -20, 32)
            self._text(ctx, "No live data", 18, 24)
            self._text(ctx, "Check Wi-Fi", 53, 22)
        else:
            if alert:
                self._draw_call(ctx, alert, True)
            elif now < self._brightness_notice_until:
                level = self.controller.eeh_brightness if self._brightness_notice_kind == "EEH" else self.controller.ring_brightness
                self._text(ctx, self._brightness_notice_kind, -22, 30)
                self._text(ctx, "%d%%" % round(level * 100), 27, 52)
            elif now < self.controls.message_until:
                self._draw_notice(ctx, self.controls.message)
            elif own_call:
                self._draw_call(ctx, own_call)
            elif self.idle_pages.active(now):
                self._draw_idle(ctx, now)
            else:
                self._draw_member(ctx)
        if demo and not graphical_idle and self.showcase is None and not self.menu_open:
            overview = not alert and not own_call and not self.settings_open and not self.controller.own_view and not self.controller.detail_view
            self._text(ctx, "DEMO", 115 if overview else 104, 8 if overview else 16, 70, (0.5, 0.65, 0.7))
        self._draw_showcase_footer(ctx)
        ctx.restore()

    def _observe_idle(self, now):
        self._observe_notifications(now)
        self.idle_pages.observe(self._status_payload(), self.controller.live(now), now)
        weather, fresh, elapsed = self._weather(now)
        local = self._local_weather_time(weather, elapsed)
        theme = self.themes.resolve(local, photo_available=self.assets.photo_available())
        sky = self._sky(weather, elapsed, local)
        pages = ["weather", "rain", "clock", "moon"]
        upcoming = sky.get("next_shower") or {}
        if sky.get("active_showers") or 0 <= upcoming.get("peak_in_days", 999) <= 7:
            pages.append("meteors")
        if theme.get("advent"):
            pages.append("advent")
        if self._phone_clock_role():
            pages = ["clock"]
        self.idle_pages.set_pages(pages, now)
        if self.showcase is not None:
            page = (self._showcase_stage or {}).get("page")
            if page in ("weather", "rain", "clock", "moon", "meteors", "advent"):
                self.idle_pages.set_pages([page], now)
                self.idle_pages.preview(now)
            else:
                # Zero quiet delay belongs to the curated idle scenes only.
                # Detail/status cues must stay on their actual phone view.
                self.idle_pages.set_pages([], now)
            return
        if (self.settings_open or self.menu_open or self._settings_hold_started is not None
                or now < self._brightness_notice_until or now < self.controls.message_until
                or self.controls.is_busy or self.notifications_open
                or self._visible_notification(now)):
            self.idle_pages.touch(now)

    def _weather(self, now):
        weather = (self.controller.payload or {}).get("weather")
        weather = weather if isinstance(weather, dict) else {}
        elapsed = max(0, now - (self.controller.received_ms or 0))
        fresh = (weather.get("live") is True and weather.get("stale") is not True
                 and data_fresh(weather, elapsed, max_age_seconds=1800))
        return weather, fresh, elapsed

    @staticmethod
    def _local_weather_time(weather, elapsed):
        if not isinstance(weather, dict):
            return None
        stamp = weather.get("now_unix")
        offset = weather.get("utc_offset_seconds")
        if (isinstance(stamp, (int, float)) and not isinstance(stamp, bool)
                and isinstance(offset, (int, float)) and not isinstance(offset, bool)
                and 1577836800 <= stamp <= 4102444800 and -86400 < offset < 86400):
            # ESP32 MicroPython uses a2000 epoch; desktop Python uses1970.
            epoch = 946684800 if time.gmtime(0)[0] == 2000 else 0
            try:
                return time.gmtime(int(stamp + offset + elapsed // 1000 - epoch))
            except (ValueError, OverflowError):
                return None
        return None

    def _sky(self, weather, elapsed, local):
        stamp = weather.get("now_unix")
        stamp = (int(stamp + elapsed // 1000) if isinstance(stamp, (int, float))
                 and not isinstance(stamp, bool) and 946684800 <= stamp < 4133980800 else None)
        if stamp != self._sky_key or self._sky_value is None:
            self._sky_key, self._sky_value = stamp, sky_snapshot(stamp, local)
        return self._sky_value

    def _draw_idle(self, ctx, now):
        page = self.idle_pages.page(now) or ("clock" if self._phone_clock_role() else "weather")
        if page == 'clock' and self.showcase is None and not self.demo_mode:
            now = now//1000*1000
        weather, fresh, elapsed = self._weather(now)
        local = self._local_weather_time(weather, elapsed)
        sky = self._sky(weather, elapsed, local)
        theme = self.themes.resolve(local, photo_available=self.assets.photo_available())
        asset_id = theme["id"]
        def photo_draw(canvas, tick):
            return self.assets.draw_photo(canvas, tick, theme_id=asset_id)
        theme["photo_draw"] = photo_draw
        def christmas_draw(canvas, selected_page, age):
            return self.christmas_art.draw(canvas,selected_page,theme.get('advent_day'),age)
        theme['christmas_draw']=christmas_draw
        render_theme = "photo" if self.assets.photo_available(asset_id) else theme["id"]
        # Independent dials own their full-screen background; skip outer
        # theme navigation chrome which would overlap the expanded face.
        if page == "clock" and self.clock_style in ("celestial", "tokyoflash", "radar", "flip", "analogue", "corpus", "haute_celestial", "neon_orrery", "mondaine", "great_british_railways"):
            render_theme = "original"
        clock_draw = None
        if self.clock_style != "original":
            def clock_draw(canvas, palette):
                return draw_clock_content(canvas, self.clock_style, weather, local, elapsed, now,
                                          palette=palette, sky=sky, artwork=self.clock_art.draw)
            theme["clock_draw"] = clock_draw
        own_rgb = own_colour(self._status_payload(), self.controller.live(now), now, 1.0)
        if page != self._idle_draw_page:
            self._idle_draw_page = page
            self._idle_entered_ms = now
        theme["page_age_ms"]=max(0,now-self._idle_entered_ms)
        progress = max(0, min(1, (now - self._idle_entered_ms) / 240))
        ctx.save()
        if progress < 1:
            ctx.rgb(0.015, 0.025, 0.05).rectangle(-120, -120, 240, 240).fill()
            scale = 0.91 + 0.09 * (1 - (1 - progress) ** 3)
            ctx.scale(scale, scale)
        demo = self.demo_mode or bool((self.controller.payload or {}).get("demo"))
        if not draw_astro_face(ctx, page, weather, fresh, local, elapsed, now, own_rgb, demo=demo, sky=sky):
            if not draw_theme_face(ctx, page, render_theme, weather, fresh, local, elapsed, now,
                                   own_rgb, demo=demo, context=theme):
                parallax = (self.config.get("space_tilt") is True and self.space_inputs.motion_valid
                            and render_theme == "original" and page in ("weather", "rain", "clock"))
                if parallax:
                    ctx.rgb(.015, .025, .05).rectangle(-120, -120, 240, 240).fill()
                    ctx.save()
                    ctx.translate(max(-1, min(1, self.space_inputs.tilt[0])) * 4,
                                  max(-1, min(1, self.space_inputs.tilt[1])) * 4)
                try:
                    draw_idle_face(ctx, page, weather, fresh, local, elapsed, now, own_rgb,
                                   demo=demo, clock_draw=clock_draw)
                finally:
                    if parallax:
                        ctx.restore()
        ctx.restore()

    def _draw_settings(self, ctx):
        self._text(ctx, "SETTINGS", -67, 25, 180)
        rows = (("RING", self.controller.ring_brightness), ("EEH", self.controller.eeh_brightness),
                ("THEME", "Auto" if self.themes.selection == "auto" else next(item["name"] for item in self.themes.catalog() if item["id"] == self.themes.selection)),
                ("CLOCK", next(item["name"] for item in get_clock_catalog() if item["id"] == self.clock_style)),
                ("MATRIX CALL", "%d%%" % round(self.matrix.call_brightness * 100)),
                ("DEMO", "Play all themes"),
                ("SAND FALL", ("Down", "Left", "Up", "Right")[self.matrix.focus_direction]),
                ("FOCUS LIGHT", "%d%%" % round(self.matrix.focus_brightness*100)))
        start = max(0, self.settings_selected - 1)
        for index in range(start, min(len(rows), start + 2)):
            label, level = rows[index]
            row = index - start
            settings_row(ctx, row, level if index < 2 else 0, self.settings_selected == index)
            y = -18 + row * 57
            colour = (0.25, 1, 0.85) if self.settings_selected == index else (0.6, 0.65, 0.7)
            if index < 2:
                self._text(ctx, label, y - 11, 20, 84, colour, x=-49)
                self._text(ctx, "%d%%" % round(level * 100), y, 34, 103, colour, x=48)
            else:
                self._text(ctx, label, y - 16, 12, 120, colour)
                self._text(ctx, level, y + 5, 25, 192, colour, minimum_size=16)
        finish = "PLAY" if self.settings_selected == 5 else "DONE"
        self._text(ctx, ("ENTER: " if self._keyboard_present() else "C: ") + finish, 88, 18, 152, (0.6, 0.7, 0.7))

    def _draw_menu(self,ctx):
        presence=(self._status_payload().get('own') or {}).get('presence') or {}
        state='ON' if presence.get('state')=='dnd' else 'OFF' if presence.get('state')=='available' else '?'
        labels=('Speed dials','DND: '+state,'Test notification' if self._phone_clock_role() else 'Notifications','Settings','Demo tour','Focus orbit','Exit app')
        self._text(ctx,'MENU',-84 if self.showcase else -91,27,160,(.24,.90,.83))
        self._text(ctx,'%d / 7'%(self.menu_selected+1),-61 if self.showcase else -68,11,80,(.6,.7,.8))
        start=max(0,min(4,self.menu_selected-1))
        for row,index in enumerate(range(start,min(7,start+3))):
            y=-36+row*45
            selected=index==self.menu_selected
            ctx.rgb(.025,.060,.085).round_rectangle(-94,y-18,188,37,10).fill()
            ctx.line_width=1.5 if selected else .7
            ctx.rgb(*((.24,.90,.83) if selected else (.12,.25,.30))).round_rectangle(-94,y-18,188,37,10).stroke()
            self._text(ctx,labels[index],y,23,173,(.86,1,.97) if selected else (.50,.65,.72),minimum_size=16)
        self._text(ctx,'F/B MOVE   C SELECT',94,11,141,(.62,.75,.79))
        self._text(ctx,'A BACK',112,9,82,(.62,.75,.79))
        if self.demo_mode and self.showcase is None:self._text(ctx,'DEMO',-113,8,50,(.55,.70,.75))

    def _draw_showcase_intro(self, ctx, now):
        stage = self._showcase_stage
        backdrop(ctx, now, (0, 145, 25))
        self._text(ctx, "DEMO TOUR", -70, 19, 150, (.31, .90, 1))
        self._text(ctx, "THEME %d / %d" % (stage["theme_index"] + 1, stage["theme_count"]), -39, 16)
        self._text(ctx, stage["theme_name"], 2, 34, 202, minimum_size=22)
        caption = "%d FEATURES" % stage["step_count"] if stage.get("available", True) else "ART UNAVAILABLE"
        self._text(ctx, caption, 42, 17, 175, (.65, .75, .85))
        self._text(ctx, "C PAUSE / F EXIT", 73, 13, 174, (.65, .75, .85))

    def _draw_showcase_footer(self, ctx):
        if self.showcase is None:
            return
        stage = self._showcase_stage
        notification = stage.get("feature") in ("notification", "team", "team_detail", "menu")
        y = -109 if notification else 106
        ctx.rgb(.012, .026, .055).round_rectangle(-58, y - 8, 116, 16, 6).fill()
        prefix = "DEMO PAUSE" if self.showcase.paused else "DEMO"
        self._text(ctx, "%s %d/%d %d/%d" % (prefix, stage["theme_index"] + 1, stage["theme_count"],
                   stage["step_index"] + 1, stage["step_count"]), y, 9, 112, (1, .79, .36), minimum_size=8)

    def _draw_notice(self, ctx, message):
        notice_panel(ctx)
        words = str(message).split()
        middle = max(1, len(words) // 2)
        self._text(ctx, " ".join(words[:middle]), -17, 25)
        self._text(ctx, " ".join(words[middle:]), 19, 25)

    def _draw_caller_name(self, ctx, name):
        cached = getattr(self, '_caller_name_layout', None)
        if cached is None or cached[0] != name:
            def measure(value, size):
                ctx.font_size = size
                return ctx.text_width(value)
            size, lines = fit_name(name, measure)
            cached = self._caller_name_layout = (name, size, lines)
        for line, y, width in cached[2]:
            self._text(ctx, line, y, cached[1], width+1)

    def _draw_call(self, ctx, call, incoming=False):
        colour = tuple(value / 255 for value in call_colour(call))
        label = call_label(call)
        route = (call.get("queue_name") or call.get("queue_number") or
                 call.get("ring_group_name") or call.get("ring_group_number") or call.get("ddi") or "")
        state = call.get('state')
        elapsed = self.controller.call_elapsed(call, self.clock_ms)
        timer = ('%d:%02d:%02d' % (elapsed // 3600, elapsed // 60 % 60, elapsed % 60)
                 if elapsed is not None and elapsed >= 3600 else
                 '%02d:%02d' % (elapsed // 60, elapsed % 60) if elapsed is not None else '')
        beloved = partner_call(call, self.config, self.demo_mode)
        if beloved and self.config.get('partner_animation','bunny') != 'standard':
            self._text(ctx, str(self.config.get("partner_name") or "Partner"), -76, 38, 182)
            self._text(ctx, str(self.config.get("partner_surname") or ""), -40, 24, 194)
            if self.config.get('partner_animation','bunny') == 'hearts':
                draw_love(ctx,self.clock_ms)
            elif timer:
                ctx.save()
                ctx.translate(0, -6)
                ctx.scale(.84, .84)
                draw_bunny(ctx, self.clock_ms)
                ctx.restore()
            else:
                draw_bunny(ctx, self.clock_ms)
            if timer:
                self._text(ctx, timer, 106, 17, 140, colour)
            return
        if not incoming:
            self._text(ctx, 'ON HOLD' if state in ('hold','held') else 'ON CALL' if state in ('connected','busy') else 'CALLING',
                       -76, 22, 190, colour)
            peer = self._named_peer(call)
            if peer:
                self._text(ctx, peer, -28, 44, 210, minimum_size=18)
            else:
                self._draw_number(ctx, call.get('peer_number') or call.get('peer_extension'), y=-22, size=32)
            if timer:
                self._text(ctx, timer, 40, 39, 194, minimum_size=27)
            else:
                self._text(ctx, 'DIALLING' if state == 'dialing' else 'RINGING', 38, 24, 190, colour)
            direction = 'OUTGOING' if call.get('direction') == 'outbound' else 'INCOMING' if call.get('direction') == 'inbound' else 'CALL'
            self._text(ctx, direction + ' / ' + (route or label.replace('PRIORITY / ', '')), 84, 14, 194, colour, minimum_size=10)
            return
        peer = self._named_peer(call)
        if peer:
            self._text(ctx, "PRIORITY" if call.get("priority") else label, -94, 22 if call.get("priority") else 14, 136, colour, minimum_size=10)
            self._draw_caller_name(ctx, peer)
            self._text(ctx, route or (label.replace("PRIORITY / ", "") if call.get("priority") else "INCOMING CALL"), 94, 18, 136, colour, minimum_size=10)
            return
        self._text(ctx, "PRIORITY" if call.get("priority") else label, -63, 24, 190, colour)
        if peer:
            self._text(ctx, peer, -20, 48, 210, minimum_size=18)
            number_lines = 0
        else:
            number_lines = self._draw_number(ctx, call.get("peer_number"), y=5, size=34)
        detail = route or (label.replace("PRIORITY / ", "") if call.get("priority") else "")
        self._text(ctx, detail, 84 if peer and number_lines > 1 else 72,
                   18 if peer and number_lines > 1 else 20, 178,
                   colour if call.get("priority") else (0.7, 0.75, 0.8))

    def _draw_member(self, ctx):
        if not self.controller.own_view and not self.controller.detail_view and 0 < len(self.controller.page_team()) <= 4:
            self._draw_team_overview(ctx)
            return
        member = self.controller.focused()
        if not member:
            self._text(ctx, "No team", 0, 28)
            return
        name = "ME" if self.controller.own_view else initials(member.get("name"), member.get("extension"))
        colour = self._member_colour(member)
        calls = member.get("calls") or []
        if calls:
            self._text(ctx, name, -63, 30, 180, colour)
            call = calls[0]
            if not self.controller.own_view:
                if call.get("kind") == "internal":
                    self._draw_number(ctx, call.get("peer_extension") or call.get("peer_number"), y=-9, size=44)
                    self._text(ctx, call.get("peer_first_name") or "", 38, 28, 205, minimum_size=18)
                else:
                    self._text(ctx, "External", 4, 38, 210)
                if len(calls) > 1:
                    self._text(ctx, "+%d" % (len(calls) - 1), -63, 18, 48, x=76)
                return
            peer = self._named_peer(call)
            if peer:
                self._text(ctx, peer, -20, 44, 210, minimum_size=18)
                number_lines = 0
            else:
                number_lines = self._draw_number(ctx, call.get("peer_number"), y=4, size=34)
            self._text(ctx, call_label(call), 82 if peer and number_lines > 1 else 70,
                       18 if peer and number_lines > 1 else 20, 180,
                       tuple(value / 255 for value in call_colour(call)))
            if len(calls) > 1:
                self._text(ctx, "+%d" % (len(calls) - 1), -63, 18, 48, x=76)
        else:
            self._text(ctx, name, -2, 72, 200, colour)

    def _member_colour(self, member):
        colours = {"idle": (0.15, 1, 0.25), "busy": (1, 0.2, 0.2),
                   "ringing": (1, 0.65, 0.05), "unknown": (0.45, 0.45, 0.5)}
        if self.controller.own_view:
            return tuple(v / 255 for v in own_colour(self._status_payload(), self.controller.live(self.clock_ms), self.clock_ms, 1.0))
        return colours.get(member.get("state"), colours["unknown"])

    def _draw_team_overview(self, ctx):
        team = self.controller.held_team(self.clock_ms) or self.controller.page_team()
        positions=((-48,-50),(48,-50),(-52,18),(52,18))
        labels=('F','B','E','C')
        for index, member in enumerate(team[:4]):
            x,y=positions[index]
            name = initials(member.get("name"), member.get("extension"))
            colour = self._member_colour(member)
            speed_card(ctx,x,y,colour,ringing=member.get('state')=='ringing',now=self.clock_ms)
            self._text(ctx,labels[index],y-18,10,14,colour,x=x-32)
            calls = member.get("calls") or []
            if calls:
                call = calls[0]
                self._text(ctx,name,y-14,18,61,colour,x=x)
                if call.get("kind") == "internal":
                    label = self.controller.team_call_label(member, call, self.clock_ms)
                    self._text(ctx,label,y+5,20,73,x=x,minimum_size=16)
                    self._text(ctx,call.get('peer_first_name') or '',y+22,12,73,(.7,.75,.8),x=x,minimum_size=10)
                else:
                    self._text(ctx,self.controller.team_call_label(member,call,self.clock_ms),y+10,18,80,x=x)
            else:
                self._text(ctx,name,y+5,34,75,colour,x=x,minimum_size=22)
        speed_card(ctx,0,80,(1,.45,.70),crowned=True)
        self._text(ctx,'D',62,10,14,(1,.45,.70),x=-32)
        self._text(ctx,str(self.config.get('partner_name') or 'Partner'),87,23,75,(1,.77,.86),minimum_size=15)
        if self.showcase is None:
            ctx.rgb(.025,.080,.10).round_rectangle(-27,-113,54,17,7).fill()
            self._text(ctx,'A MENU',-104,10,48,(.30,.92,.85))


__app_export__ = ThreeCXMonitor
