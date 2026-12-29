"""Views 0 & 1: Fullscreen IP Camera + 3D Printer Camera (Xiaomi C100) with frosted-glass HUD."""

from __future__ import annotations

import datetime
import time

from PIL import Image, ImageDraw

from ...constants import VIEW_CAMERA, VIEW_PRINTER_CAM
from ...state import AppState, CameraState, PrinterStatus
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


def _render_printer_live_hud(
    canvas: Image.Image,
    frame: Image.Image,
    hits: list[HitZone],
    *,
    cam_name: str,
    fps: float,
    ps: PrinterStatus,
) -> None:
    clock_str = datetime.datetime.now().strftime("%H:%M")
    canvas.paste(frame.convert("RGBA"), (0, 0))

    # --- Top-left status badge ---
    st = ps.state if ps.online else "offline"
    state_meta = {
        "printing":  ("Tlačí", M_ORANGE),
        "preparing": ("Príprava", M_AMBER),
        "paused":    ("Pauza", M_AMBER),
        "complete":  ("Hotovo", M_MINT),
        "error":     ("Chyba", M_CORAL),
        "idle":      ("Pripravená", M_MINT),
        "offline":   (cam_name, M_ORANGE),
    }
    st_label, st_col = state_meta.get(st, (cam_name, M_ORANGE))
    badge_txt = f"{cam_name} • {st_label}" if ps.online else cam_name
    bw = min(230, max(94, len(badge_txt) * 6 + 34))
    draw_glass_surface(canvas, (10, 10, 10 + bw, 34), radius=12, fill=(10, 14, 22, 168), border=(255, 255, 255, 34), shadow=False)
    pulse = (int(time.time()) % 2) == 0
    dot_col = (*st_col, 255) if (st != "printing" or pulse) else (*st_col, 150)
    draw_aa_circle(canvas, 22, 22, 3, fill=dot_col, glow=(*st_col, 95) if st == "printing" and pulse else None)
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (31, 22), badge_txt, size=11, color=M_TXT, weight="semibold", anchor="lm")

    # --- Top-right nozzle & bed temperature pill (when printer online) ---
    if ps.online:
        nt_s = f"{round(ps.nozzle_temp)}°" + (f"/{round(ps.nozzle_target)}°" if ps.nozzle_target >= 1 else "")
        bt_s = f"{round(ps.bed_temp)}°" + (f"/{round(ps.bed_target)}°" if ps.bed_target >= 1 else "")
        temp_txt = f"T {nt_s}  •  B {bt_s}"
        tw = min(195, max(106, len(temp_txt) * 6 + 22))
        tx0 = 470 - tw
        draw_glass_surface(canvas, (tx0, 10, 470, 34), radius=12, fill=(10, 14, 22, 168), border=(255, 255, 255, 34), shadow=False)
        draw = ImageDraw.Draw(canvas)
        t_col = M_ORANGE if ps.nozzle_temp >= 60 else M_TXT_SUB
        b_col = M_AMBER if ps.bed_temp >= 45 else M_TXT_SUB
        # Split into crisp nozzle + bed segments
        mid_x = tx0 + tw // 2
        draw_text(draw, (tx0 + 10, 22), f"T {nt_s}", size=11, color=t_col, weight="semibold", anchor="lm")
        draw_text(draw, (460, 22), f"B {bt_s}", size=11, color=b_col, weight="semibold", anchor="rm")
        if abs((tx0 + 10) - mid_x) > 30:
            draw_text(draw, (mid_x + 2, 22), "•", size=10, color=M_TXT_MUTED, anchor="mm")

    # --- Bottom nav circles (prev / next) ---
    active_job = ps.online and st in ("printing", "preparing", "paused", "complete", "error")
    btn_cy = 286 if active_job else 292
    draw_aa_circle(canvas, 25, btn_cy, 17, fill=(10, 14, 22, 168), outline=(255, 255, 255, 36))
    draw_aa_circle(canvas, 455, btn_cy, 17, fill=(10, 14, 22, 168), outline=(255, 255, 255, 36))
    hits.append(HitZone(0, 256, 52, 320, "prev"))
    hits.append(HitZone(428, 256, 480, 320, "next"))

    if active_job:
        # Wide frosted-glass Print Telemetry Card (replaces standard clock pill)
        draw_glass_surface(
            canvas,
            (50, 256, 430, 314),
            radius=16,
            fill=(10, 14, 22, 192),
            border=(*st_col, 92),
            shadow=True,
        )
        hits.append(HitZone(50, 254, 430, 320, "launcher"))

        pct = max(0.0, min(100.0, ps.progress))
        pct_str = f"{round(pct):d}%"

        # Progress bar (x=64..416, y=288..294)
        bar_x0, bar_y0, bar_x1, bar_y1 = 64, 288, 416, 294
        draw_translucent_pill(canvas, (bar_x0, bar_y0, bar_x1, bar_y1), fill=(255, 255, 255, 32), radius=3)
        fill_w = int(round((bar_x1 - bar_x0) * pct / 100.0))
        if fill_w >= 4:
            if st == "complete":
                stops = [(0.0, M_MINT), (1.0, (96, 245, 190))]
            elif st == "paused":
                stops = [(0.0, M_AMBER), (1.0, (255, 224, 102))]
            elif st == "error":
                stops = [(0.0, M_CORAL), (1.0, (255, 128, 128))]
            else:
                stops = [(0.0, M_ORANGE), (0.55, M_AMBER), (1.0, M_MINT)]
            draw_gradient_bar(canvas, bar_x0, bar_y0, bar_x0 + fill_w, bar_y1, stops, radius=3)

        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (25, btn_cy - 1), "‹", size=20, color=M_TXT, weight="medium", anchor="mm")
        draw_text(draw, (455, btn_cy - 1), "›", size=20, color=M_TXT, weight="medium", anchor="mm")

        # Row 1: Big % | Remaining + ETA | Layer (or elapsed)
        draw_text(draw, (64, 272), pct_str, size=19, color=st_col, weight="display_semibold", anchor="lm")

        if st == "complete":
            el_txt = f"  •  {_fmt_duration_sk(ps.time_elapsed_s)}" if ps.time_elapsed_s > 0 else ""
            mid_txt = f"Tlač dokončená!{el_txt}"
            mid_col = M_MINT
        elif st == "preparing":
            mid_txt = "Nahrievanie a kalibrácia..."
            mid_col = M_AMBER
        elif st == "paused":
            mid_txt = f"Pozastavené  •  Zostáva {_fmt_duration_sk(ps.time_left_s)}" if ps.time_left_s > 0 else "Tlač pozastavená"
            mid_col = M_AMBER
        elif st == "error":
            mid_txt = "Chyba tlače!"
            mid_col = M_CORAL
        elif ps.time_left_s > 0:
            mid_txt = f"Zostáva {_fmt_duration_sk(ps.time_left_s)}  •  Hotovo {_fmt_eta_sk(ps.time_left_s)}"
            mid_col = M_TXT
        else:
            mid_txt = f"Tlačí  •  {_fmt_duration_sk(ps.time_elapsed_s)}" if ps.time_elapsed_s > 0 else "Prebieha tlač..."
            mid_col = M_TXT

        draw_text(draw, (124, 272), mid_txt, size=12, color=mid_col, weight="semibold", anchor="lm")

        if ps.total_layers > 0:
            right_top = f"V {ps.layer}/{ps.total_layers}"
            draw_text(draw, (416, 272), right_top, size=11, color=M_TXT_SUB, weight="semibold", anchor="rm")
        elif ps.time_elapsed_s > 0 and st == "printing":
            draw_text(draw, (416, 272), _fmt_duration_sk(ps.time_elapsed_s), size=10, color=M_TXT_SUB, weight="medium", anchor="rm")

        # Row 2 (below bar): Filename on left | clock + fps on right
        fn = _truncate(ps.filename or ps.model or "3D Tlač", 34)
        draw_text(draw, (64, 304), fn, size=10, color=M_TXT_SUB, weight="medium", anchor="lm")
        fps_part = f"  •  {fps:.0f} fps" if fps >= 0.5 else ""
        draw_text(draw, (416, 304), f"{clock_str}{fps_part}", size=10, color=M_TXT_MUTED, weight="medium", anchor="rm")
        return

    # Idle (printer online, not currently printing) or Offline fallback pill
    draw_glass_surface(canvas, (56, 274, 424, 310), radius=17, fill=(10, 14, 22, 178), border=(255, 255, 255, 36), shadow=True)
    hits.append(HitZone(56, 270, 424, 320, "launcher"))

    if ps.online:
        draw_aa_circle(canvas, 73, 292, 4, fill=(*M_MINT, 255))
        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (25, btn_cy - 1), "‹", size=20, color=M_TXT, weight="medium", anchor="mm")
        draw_text(draw, (455, btn_cy - 1), "›", size=20, color=M_TXT, weight="medium", anchor="mm")
        model_s = _truncate(ps.model or "Ender-3 V3 Plus", 18)
        draw_text(draw, (84, 292), f"{model_s}  •  Pripravená", size=12, color=M_TXT, weight="semibold", anchor="lm")
        fps_part = f" • {fps:.0f}fps" if fps >= 0.5 else ""
        draw_text(draw, (410, 292), f"{clock_str}{fps_part}", size=11, color=M_TXT_SUB, weight="medium", anchor="rm")
    else:
        draw_aa_circle(canvas, 74, 292, 4, fill=(*M_CORAL, 255) if pulse else (140, 34, 42, 230))
        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (25, btn_cy - 1), "‹", size=20, color=M_TXT, weight="medium", anchor="mm")
        draw_text(draw, (455, btn_cy - 1), "›", size=20, color=M_TXT, weight="medium", anchor="mm")
        draw_text(draw, (84, 292), "LIVE", size=10, color=M_CORAL, weight="bold", anchor="lm")
        draw_text(draw, (124, 292), "Tlačiareň offline", size=12, color=M_TXT_SUB, weight="medium", anchor="lm")
        fps_part = f"  •  {fps:.0f} fps" if fps >= 0.5 else ""
        draw_text(draw, (410, 292), f"{clock_str}{fps_part}", size=12, color=M_TXT, weight="semibold", anchor="rm")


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
        ps = PrinterStatus(**state.printer_status.__dict__)
        auto_cycle = state.auto_cycle

    if frame is not None:
        _render_printer_live_hud(
            canvas,
            frame,
            hits,
            cam_name=cam_name,
            fps=fps,
            ps=ps,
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

    if ps.online and ps.state in ("printing", "paused", "preparing", "complete"):
        eta_s = f" • Hotovo {_fmt_eta_sk(ps.time_left_s)}" if ps.time_left_s > 0 else ""
        info_s = f"Tlač {round(ps.progress)}%{eta_s}  •  T {round(ps.nozzle_temp)}° / B {round(ps.bed_temp)}°"
        draw_text(draw, (240, 198), info_s, size=12, color=M_MINT, weight="semibold", anchor="mm")
    else:
        draw_text(draw, (240, 198), "Xiaomi Smart Camera C100 + Creality Ender-3 V3 Plus", size=11, color=M_TXT_SUB, anchor="mm")
    draw_text(draw, (240, 218), "Dlhý dotyk alebo Znova: znova pripojiť stream", size=11, color=M_TXT_MUTED, anchor="mm")

    draw_modern_dock(canvas, VIEW_PRINTER_CAM, auto_cycle, hits, ctx_label="Znova", ctx_action="printer_cam_reconnect", ctx_color=M_ORANGE)

