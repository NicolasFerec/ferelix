package app.ferelix

internal fun Obj.posterFraction(): Float {
    val view = obj("user_view") ?: this
    if (view.str("resume_active") == "false") return 0f
    val percent = str("progress_percent").toDoubleOrNull()
    if (percent != null) return (percent / 100).toFloat().coerceIn(0f, 1f)
    // Older servers only include the nested view on physical file cards.
    if (view === this || view.str("resume_active") != "true") return 0f
    val duration = view.num("duration_seconds").takeIf { it > 0 } ?: num("duration")
    if (duration <= 0) return 0f
    return (view.num("position_seconds") / duration).toFloat().coerceIn(0f, 1f)
}
