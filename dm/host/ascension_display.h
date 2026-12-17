// Ascension Mac presentation policy. Keep user overrides and the frame generator independent.
// Adapted from nxnative 61b000a36 (#3816) and 78fde7f1e (#4102).
#pragma once
static inline int asc_host_pacing(int full, int variable, int hz, int fps, int explicit_link, int framegen) {
    return full && variable && hz >= 120 && hz % 120 == 0 && (fps == 60 || fps == 30) && !explicit_link && !framegen;
}
static inline double front_mac_drawable_scale(int fullscreen, int hidpi, double w, double h, double native_w, double native_h) {
    if (!fullscreen || !hidpi || w <= 0 || h <= 0 || native_w <= 0 || native_h <= 0) return 1;
    double sx = native_w / w, sy = native_h / h;
    double scale = sx < sy ? sx : sy;
    return scale < 1 ? scale : 1;
}
