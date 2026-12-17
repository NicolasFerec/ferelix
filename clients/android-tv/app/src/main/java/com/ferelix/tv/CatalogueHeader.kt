package com.ferelix.tv

import androidx.compose.foundation.*
import androidx.compose.foundation.interaction.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*

@Composable
fun CatalogueButton(
    label: String,
    modifier: Modifier = Modifier,
    icon: Glyph? = null,
    iconOnly: Boolean = false,
    active: Boolean = false,
    primary: Boolean = false,
    tab: Boolean = false,
    onClick: () -> Unit,
) {
    val interaction = remember { MutableInteractionSource() }
    val focused by interaction.collectIsFocusedAsState()
    val hovered by interaction.collectIsHoveredAsState()
    val hot = focused || hovered
    val shape = RoundedCornerShape(if (iconOnly) 5.dp else 9.dp)
    val color =
        when {
            primary -> if (hot) Color(0xff267bff) else Blue
            hot -> Color.White.copy(.16f)
            tab -> Color.White.copy(if (active) .085f else 0f)
            else -> Panel
        }
    val tint =
        when {
            active && !tab -> Highlight
            tab && !hot && !active -> Muted
            else -> Color.White
        }
    val border =
        when {
            focused -> if (primary) Color.White else Highlight
            tab || primary -> Color.Transparent
            active -> Highlight.copy(.5f)
            else -> Color.White.copy(.13f)
        }
    Box(modifier) {
        Row(
            Modifier.height(if (tab) 35.dp else 39.dp)
                .clip(shape)
                .background(color)
                .border(if (focused) 2.dp else 1.dp, border, shape)
                .semantics {
                    if (iconOnly) contentDescription = label
                    if (tab) selected = active
                }
                .clickable(
                    interactionSource = interaction,
                    indication = null,
                    role = if (tab) Role.Tab else Role.Button,
                    onClick = onClick,
                )
                .padding(horizontal = if (iconOnly) 10.dp else if (primary) 17.dp else 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(7.dp, Alignment.CenterHorizontally),
        ) {
            if (icon != null) Symbol(icon, tint, 19.dp)
            if (!iconOnly)
                Text(
                    label,
                    color = tint,
                    fontSize = 14.sp,
                    fontWeight = if (primary) FontWeight.SemiBold else FontWeight.Medium,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
        }
        if (hot && iconOnly && !tab)
            androidx.compose.ui.window.Popup(
                alignment = Alignment.BottomCenter,
                offset =
                    androidx.compose.ui.unit.IntOffset(
                        0,
                        with(androidx.compose.ui.platform.LocalDensity.current) {
                            32.dp.roundToPx()
                        },
                    ),
            ) {
                Text(
                    label,
                    Modifier.background(Night, Corners)
                        .border(1.dp, Muted.copy(.35f), Corners)
                        .padding(horizontal = 10.dp, vertical = 5.dp),
                    fontSize = 13.sp,
                    color = Color.White,
                )
            }
    }
}

@Composable
fun CatalogueHeader(
    libraries: List<Obj>,
    active: String,
    initial: String = "",
    go: (String) -> Unit,
) {
    val tabs =
        listOf("home" to tr(R.string.home), "watchlist" to tr(R.string.watchlist)) +
            libraries.map {
                "library/${it.int("id")}/${if(it.str("library_type")=="movie")"movie" else "series"}" to
                    it.str("name")
            }
    Row(
        Modifier.fillMaxWidth().height(64.dp).padding(horizontal = 32.dp).focusGroup(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Logo()
        LazyRow(
            Modifier.weight(1f).focusGroup(),
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            state =
                rememberLazyListState(
                    tabs.indexOfFirst { it.first == initial.ifEmpty { active } }.coerceAtLeast(0)
                ),
        ) {
            items(tabs, key = { it.first }) { (route, label) ->
                CatalogueButton(
                    label,
                    (if (initial == route) Modifier.initialFocus() else Modifier).widthIn(
                        max = 180.dp
                    ),
                    tab = true,
                    active = active == route,
                ) {
                    go(route)
                }
            }
        }
        for ((route, icon) in listOf("search" to Glyph.Search, "settings" to Glyph.Settings)) {
            CatalogueButton(
                tr(if (route == "search") R.string.search else R.string.settings),
                if (initial == route) Modifier.initialFocus() else Modifier,
                icon,
                iconOnly = true,
                active = active == route,
                tab = true,
            ) {
                go(route)
            }
        }
    }
    HorizontalDivider(color = Color.White.copy(.06f))
}
