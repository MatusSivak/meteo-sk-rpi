"""Views 0 & 1: Fullscreen IP Camera + 3D Printer Camera (Xiaomi C100) with frosted-glass HUD."""

from __future__ import annotations

import datetime
import time

from PIL import Image, ImageDraw

from ...constants import VIEW_CAMERA, VIEW_PRINTER_CAM
from ...state import AppState, CameraState, PrinterStatus
from ...presentation import camera_freshness
from ..theme import (
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_MINT,
    M_ORANGE,
    M_TXT,
    M_TXT_MUTED,
    M_TXT_SUB,
    draw_aa_circle,
    draw_glass_surface,
    draw_gradient_bar,
    draw_modern_dock,
    draw_text,
    draw_translucent_pill,
    make_ambient_bg,
    temp_rgb_smooth,
)


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max(1, max_chars - 1)].rstrip() + "…"


def _fmt_duration_sk(seconds: int) -> str:
    sec = max(0, int(seconds))
    h, rem = divmod(sec, 3600)
    m = (rem + 30) // 60
    if m == 60:
        h += 1
        m = 0
    if h > 0:
        return f"{h}h {m:02d}m"
    if m > 0:
        return f"{m} min"
    return "< 1 min"


def _fmt_eta_sk(seconds_left: int) -> str:
    if seconds_left <= 0:
        return "--:--"
    eta_dt = datetime.datetime.now() + datetime.timedelta(seconds=int(seconds_left))
    return eta_dt.strftime("%H:%M")


def _render_camera_hud(canvas, frame, hits, *, view, title, status, fps, full,
                       auto_cycle, ps=None, temp=None):
    """Same navigation and fullscreen behavior for both cameras."""
    from PIL import ImageOps
    from ..theme import FONTS
    canvas.paste(ImageOps.fit(frame.convert("RGBA"), canvas.size), (0, 0))
    color = M_MINT if status["tone"] == "good" else M_AMBER if status["tone"] == "warning" else M_ACCENT
    d = ImageDraw.Draw(canvas)
    if full:
        # Never pass an old frame off as live, even with controls hidden.
        if status["tone"] != "good":
            draw_glass_surface(canvas, (10, 10, 203, 38), radius=10, fill=(10,14,22,222), border=(*color,125), shadow=False)
            draw_text(d, (20, 24), status["text"], 13, color, "bold", "lm")
        draw_glass_surface(canvas, (422, 8, 470, 52), radius=12, fill=(10,14,22,175), border=(255,255,255,48), shadow=False)
        for x,y,dx,dy in ((440,24,-1,-1),(452,24,1,-1),(440,36,-1,1),(452,36,1,1)):
            d.line([(x+dx*4,y),(x,y),(x,y+dy*4)],fill=M_TXT,width=2)
        hits.append(HitZone(0, 0, 480, 320, "camera_fullscreen"))
        return

    draw_glass_surface(canvas, (10, 8, 320, 54), radius=13, fill=(10,14,22,220), border=(255,255,255,55), shadow=False)
    draw_aa_circle(canvas, 23, 21, 4, fill=(*color,255))
    draw_text(d, (35, 21), _truncate(title, 30), 14, M_TXT, "semibold", "lm")
    info = status["text"] + (f"  ·  {fps:.0f} fps" if fps >= .5 and status["tone"] == "good" else "")
    draw_text(d, (20, 40), info, 12, color, "semibold", "lm")
    draw_glass_surface(canvas, (328, 8, 470, 54), radius=13, fill=(10,14,22,220), border=(255,255,255,55), shadow=False)
    # Corner marks use vector lines, not an unsupported font glyph.
    for x, y, dx, dy in ((341,24,1,1),(353,24,-1,1),(341,38,1,-1),(353,38,-1,-1)):
        d.line([(x+dx*4,y),(x,y),(x,y+dy*4)],fill=M_TXT,width=2)
    draw_text(d, (409, 31), "Celá plocha", 13, M_TXT, "semibold", "mm")
    hits.append(HitZone(328, 4, 480, 57, "camera_fullscreen"))
    if ps is not None:
        # Telemetry has its own area, never overlaps the navigation.
        st = ps.state if ps.online else "offline"
        label, col = {
            "printing": ("Tlačí", M_ORANGE), "paused": ("Pauza", M_AMBER),
            "preparing": ("Príprava", M_AMBER), "complete": ("Hotovo", M_MINT),
            "error": ("Chyba tlače", M_CORAL), "idle": ("Pripravená", M_MINT),
            "offline": ("Tlačiareň offline", M_TXT_SUB),
        }.get(st, (st, M_TXT_SUB))
        draw_glass_surface(canvas, (10, 207, 470, 279), radius=13, fill=(10,14,22,222), border=(*col,95), shadow=False)
        if ps.online:
            pct = max(0, min(100, ps.progress))
            draw_text(d, (21, 224), f"{label}  ·  {pct:.0f} %", 17, col, "bold", "lm")
            temps = f"T {ps.nozzle_temp:.0f}° · B {ps.bed_temp:.0f}°"
            draw_text(d, (458, 224), temps, 13, M_TXT, "semibold", "rm")
            draw_translucent_pill(canvas, (21, 241, 459, 248), (255,255,255,36), radius=3)
            if pct >= 1:
                draw_gradient_bar(canvas, 21, 241, 21+int(438*pct/100), 248, [(0.,col),(1.,M_MINT)], radius=3)
            extra = (f"Hotovo {_fmt_eta_sk(ps.time_left_s)}" if ps.time_left_s>0 else
                     f"Vrstva {ps.layer}/{ps.total_layers}" if ps.total_layers>0 else label)
            fn = ps.filename or ps.model
            while fn and FONTS.get(12,"medium").getlength(fn+"…")>280:
                fn = fn[:-1]
            draw_text(d, (21, 263), fn+("…" if fn != (ps.filename or ps.model) else ""), 12, M_TXT_SUB, "medium", "lm")
            draw_text(d, (458, 263), extra, 12, M_TXT, "medium", "rm")
        else:
            draw_text(d, (21, 230), label, 17, col, "bold", "lm")
            draw_text(d, (21, 257), "Kamera môže fungovať nezávisle.", 13, M_TXT_SUB, "medium", "lm")
    else:
        draw_glass_surface(canvas, (10, 237, 177, 279), radius=12, fill=(10,14,22,205), border=(255,255,255,45), shadow=False)
        clock = datetime.datetime.now().strftime("%H:%M")
        draw_text(d, (22, 258), clock, 21, M_TXT, "display_semibold", "lm")
        if temp is not None:
            draw_text(d, (165, 258), f"{round(temp)}°", 19, M_MINT, "semibold", "rm")
    draw_modern_dock(canvas, view, auto_cycle, hits, "Celá", "camera_fullscreen", M_ACCENT)


def render_camera(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        cam: CameraState = state.camera
        frame = cam.frame_img.copy() if cam.frame_img is not None else None
        status = cam.status
        fps = cam.fps
        fc_valid = state.forecast.valid
        fc_temp = state.forecast.temp
        auto_cycle = state.auto_cycle
        full = state.camera_fullscreen
        freshness = camera_freshness(state, cam)

    if frame is not None:
        _render_camera_hud(canvas, frame, hits, view=VIEW_CAMERA, title="IP Kamera",
                           status=freshness, fps=fps, full=full, auto_cycle=auto_cycle,
                           temp=fc_temp if fc_valid else None)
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
        ps = PrinterStatus(**state.printer_status.__dict__)
        auto_cycle = state.auto_cycle
        full = state.camera_fullscreen
        freshness = camera_freshness(state, cam)
        timeline=state.timelapse.snapshot()
        recording=next((j for j in timeline["jobs"] if j["id"]==timeline["active"]),None)

    if frame is not None:
        _render_camera_hud(canvas, frame, hits, view=VIEW_PRINTER_CAM, title=cam_name,
                           status=freshness, fps=fps, full=full, auto_cycle=auto_cycle, ps=ps)
        if recording:
            y=282 if full else 64
            draw_glass_surface(canvas,(12,y,155,y+28),radius=9,fill=(10,14,22,225),border=(*M_ORANGE,110),shadow=False)
            d=ImageDraw.Draw(canvas)
            draw_aa_circle(canvas,24,y+14,4,fill=(*M_ORANGE,255))
            draw_text(d,(34,y+14),f"REC · {recording['frames']} snímok",12,M_TXT,"semibold","lm")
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

    if ps.online and ps.state in ("printing", "paused", "preparing", "complete"):
        eta_s = f" • Hotovo {_fmt_eta_sk(ps.time_left_s)}" if ps.time_left_s > 0 else ""
        info_s = f"Tlač {round(ps.progress)}%{eta_s}  •  T {round(ps.nozzle_temp)}° / B {round(ps.bed_temp)}°"
        draw_text(draw, (240, 198), info_s, size=12, color=M_MINT, weight="semibold", anchor="mm")
    else:
        draw_text(draw, (240, 198), "Xiaomi Smart Camera C100 + Creality Ender-3 V3 Plus", size=11, color=M_TXT_SUB, anchor="mm")
    draw_text(draw, (240, 218), "Dlhý dotyk alebo Znova: znova pripojiť stream", size=11, color=M_TXT_MUTED, anchor="mm")

    draw_modern_dock(canvas, VIEW_PRINTER_CAM, auto_cycle, hits, ctx_label="Znova", ctx_action="printer_cam_reconnect", ctx_color=M_ORANGE)

