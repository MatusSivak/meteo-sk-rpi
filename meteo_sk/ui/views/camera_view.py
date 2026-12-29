"""Views 0 & 1: Fullscreen IP Camera + 3D Printer Camera (Xiaomi C100) with frosted-glass HUD."""

from __future__ import annotations

import datetime
import time

from PIL import Image, ImageDraw

from ...constants import VIEW_CAMERA, VIEW_PRINTER_CAM
from ...state import AppState, CameraState
from ..theme import (
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_ORANGE,
    M_TXT,
    M_TXT_MUTED,
    M_TXT_SUB,
    draw_aa_circle,
    draw_glass_surface,
    draw_modern_dock,
    draw_text,
    make_ambient_bg,
    temp_rgb_smooth,
)


def _render_live_hud(
    canvas: Image.Image,
    frame: Image.Image,
    hits: list[HitZone],
    *,
    badge_label: str | None,
    badge_color: tuple[int, int, int],
    fps: float,
    fc_valid: bool,
    fc_temp: float,
) -> None:
    clock_str = datetime.datetime.now().strftime("%H:%M")
    canvas.paste(frame.convert("RGBA"), (0, 0))

    # Optional subtle top-left glass camera badge (distinguishes 3D Printer camera from primary IP camera)
    if badge_label:
        bw = max(84, len(badge_label) * 7 + 26)
        draw_glass_surface(canvas, (12, 10, 12 + bw, 34), radius=12, fill=(10, 14, 22, 152), border=(255, 255, 255, 34), shadow=False)
        draw_aa_circle(canvas, 24, 22, 3, fill=(*badge_color, 255))
        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (33, 22), badge_label, size=11, color=M_TXT, weight="semibold", anchor="lm")

    # Sleek borderless floating dark-glass HUD pill (iOS / HomeKit Camera look)
    draw_glass_surface(canvas, (118, 276, 362, 310), radius=17, fill=(10, 14, 22, 168), border=(255, 255, 255, 36), shadow=True)
    draw_aa_circle(canvas, 30, 293, 17, fill=(10, 14, 22, 155), outline=(255, 255, 255, 34))
    draw_aa_circle(canvas, 450, 293, 17, fill=(10, 14, 22, 155), outline=(255, 255, 255, 34))

    hits.append(HitZone(0, 266, 62, 320, "prev"))
    hits.append(HitZone(418, 266, 480, 320, "next"))
    hits.append(HitZone(116, 272, 364, 320, "launcher"))

    pulse = (int(time.time()) % 2) == 0
    draw_aa_circle(canvas, 136, 293, 4, fill=(*M_CORAL, 255) if pulse else (140, 34, 42, 230), glow=(*M_CORAL, 110) if pulse else None)

    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (30, 292), "‹", size=20, color=M_TXT, weight="medium", anchor="mm")
    draw_text(draw, (450, 292), "›", size=20, color=M_TXT, weight="medium", anchor="mm")
    draw_text(draw, (146, 293), "LIVE", size=10, color=M_CORAL, weight="bold", anchor="lm")
    draw_text(draw, (222, 293), clock_str, size=18, color=M_TXT, weight="display_semibold", anchor="mm")
    if fc_valid:
        draw_text(draw, (286, 293), f"{round(fc_temp):d}°", size=16, color=temp_rgb_smooth(fc_temp), weight="semibold", anchor="mm")
    if fps >= 0.5:
        draw_text(draw, (332, 293), f"{fps:.0f} fps", size=10, color=M_TXT_SUB, weight="medium", anchor="mm")


def render_camera(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        cam: CameraState = state.camera
        frame = cam.frame_img.copy() if cam.frame_img is not None else None
        status = cam.status
        fps = cam.fps
        fc_valid = state.forecast.valid
        fc_temp = state.forecast.temp
        auto_cycle = state.auto_cycle

    if frame is not None:
        _render_live_hud(
            canvas,
            frame,
            hits,
            badge_label=None,
            badge_color=M_ACCENT,
            fps=fps,
            fc_valid=fc_valid,
            fc_temp=fc_temp,
        )
        return

    # Clean glass waiting / discovery screen
    canvas.paste(
        make_ambient_bg(
            "cam_wait",
            base=(10, 14, 24),
            glows=((240, 120, 220, (38, 108, 178), 72),),
        ),
        (0, 0),
    )
    draw_glass_surface(canvas, (36, 36, 444, 252), radius=20, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))
    draw_aa_circle(canvas, 240, 92, 26, fill=(*M_ACCENT, 32), outline=(*M_ACCENT, 80), glow=(*M_ACCENT, 45))
    draw_aa_circle(canvas, 240, 92, 10, fill=(*M_ACCENT, 230))
    draw_aa_circle(canvas, 240, 92, 4, fill=(10, 14, 24, 255))

    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (240, 138), "IP Kamera", size=20, color=M_TXT, weight="semibold", anchor="mm")
    is_err = any(k in status.lower() for k in ("heslo", "nenájdená", "chyba", "doplň"))
    draw_text(draw, (240, 166), status or "Pripájam kameru...", size=14, color=M_AMBER if is_err else M_ACCENT, weight="medium", anchor="mm")
    draw_text(draw, (240, 198), "Hikvision / HiLook / Annke ISAPI (MJPEG & Snapshot)", size=11, color=M_TXT_SUB, anchor="mm")
    draw_text(draw, (240, 218), "Dlhý dotyk alebo Sken: hľadať kameru v sieti", size=11, color=M_TXT_MUTED, anchor="mm")

    draw_modern_dock(canvas, VIEW_CAMERA, auto_cycle, hits, ctx_label="Sken", ctx_action="cam_rescan", ctx_color=M_ACCENT)


def render_printer_camera(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        cam: CameraState = state.printer_camera
        cam_name = state.printer_camera_name or "3D Tlačiareň"
        frame = cam.frame_img.copy() if cam.frame_img is not None else None
        status = cam.status
        fps = cam.fps
        fc_valid = state.forecast.valid
        fc_temp = state.forecast.temp
        auto_cycle = state.auto_cycle

    if frame is not None:
        _render_live_hud(
            canvas,
            frame,
            hits,
            badge_label=cam_name,
            badge_color=M_ORANGE,
            fps=fps,
            fc_valid=fc_valid,
            fc_temp=fc_temp,
        )
        return

    # Clean glass waiting screen for Xiaomi C100 / 3D Printer camera
    canvas.paste(
        make_ambient_bg(
            "printer_cam_wait",
            base=(12, 13, 22),
            glows=((240, 120, 220, (186, 98, 36), 68),),
        ),
        (0, 0),
    )
    draw_glass_surface(canvas, (36, 36, 444, 252), radius=20, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))
    draw_aa_circle(canvas, 240, 92, 26, fill=(*M_ORANGE, 34), outline=(*M_ORANGE, 88), glow=(*M_ORANGE, 48))

    # Minimal 3D printer gantry + nozzle icon inside badge
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((226, 79, 254, 105), radius=4, outline=(*M_ORANGE, 245), width=2)
    draw.line((226, 87, 254, 87), fill=(*M_ORANGE, 220), width=2)
    draw.polygon([(236, 87), (244, 87), (240, 95)], fill=(*M_TXT, 245))
    draw.line((231, 100, 249, 100), fill=(*M_AMBER, 230), width=2)

    draw_text(draw, (240, 138), f"{cam_name} • Xiaomi C100", size=19, color=M_TXT, weight="semibold", anchor="mm")
    is_err = any(k in status.lower() for k in ("chýba", "chyba", "spusti", "pridaj", "nastav", "timeout"))
    draw_text(draw, (240, 166), status or "Pripájam Xiaomi C100...", size=13, color=M_AMBER if is_err else M_ORANGE, weight="medium", anchor="mm")
    draw_text(draw, (240, 198), "Xiaomi Smart Camera C100 (go2rtc RTSP / HTTP MJPEG)", size=11, color=M_TXT_SUB, anchor="mm")
    draw_text(draw, (240, 218), "Dlhý dotyk alebo Znova: znova pripojiť stream", size=11, color=M_TXT_MUTED, anchor="mm")

    draw_modern_dock(canvas, VIEW_PRINTER_CAM, auto_cycle, hits, ctx_label="Znova", ctx_action="printer_cam_reconnect", ctx_color=M_ORANGE)

