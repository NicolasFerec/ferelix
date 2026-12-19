package app.ferelix

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.unit.*
import androidx.compose.ui.window.Dialog
import java.net.URLEncoder
import kotlinx.coroutines.*
import kotlinx.serialization.json.*

internal fun encode(value: String) = URLEncoder.encode(value, "UTF-8")

internal fun facetQuery(field: String, value: String) =
    when (field) {
        "genre" -> "&genres=" + encode(value)
        "year",
        "decade" -> "&year_from=$value&year_to=" + (value.toInt() + if (field == "decade") 9 else 0)
        "technology",
        "actor",
        "director" -> "&$field=" + encode(value)
        else -> ""
    }

@Composable
internal fun FacetPicker(
    api: Api,
    library: String,
    kind: String,
    field: String,
    label: String,
    close: () -> Unit,
    pick: (String) -> Unit,
) {
    var search by remember { mutableStateOf("") }
    var page by remember(search) { mutableIntStateOf(0) }
    var values by remember(search) { mutableStateOf(emptyList<String>()) }
    var failed by remember { mutableStateOf(false) }
    var more by remember(search) { mutableStateOf(false) }
    LaunchedEffect(search, page) {
        failed = false
        if (search.isNotBlank()) delay(250)
        try {
            val rows =
                api.call(
                        "items/filter-values?library_id=$library&kind=$kind&field=$field&q=${encode(search)}&skip=${page*50}"
                    )
                    .jsonArray
            values = values + rows.take(50).map { it.jsonPrimitive.content }
            more = rows.size > 50
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            failed = true
        }
    }
    Dialog(onDismissRequest = close) {
        Column(
            Modifier.width(380.dp).background(Panel, Corners).padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            OutlinedTextField(
                search,
                { search = it.take(200) },
                Modifier.fillMaxWidth().initialFocus().remoteInput(),
                singleLine = true,
                label = { Text(label) },
            )
            if (failed) Text(tr(R.string.error))
            LazyColumn(Modifier.heightIn(max = 300.dp)) {
                items(values) { value ->
                    CatalogueButton(value, Modifier.fillMaxWidth(), tab = true) { pick(value) }
                }
                if (more)
                    item {
                        CatalogueButton(tr(R.string.more)) {
                            more = false
                            page++
                        }
                    }
            }
        }
    }
}

private val fields =
    linkedMapOf(
        "title" to R.string.title,
        "original_title" to R.string.original_title,
        "sort_title" to R.string.sort_title,
        "overview" to R.string.overview_label,
        "genre" to R.string.genre,
        "director" to R.string.film_director,
        "actor" to R.string.actor,
        "studio" to R.string.studio,
        "country" to R.string.country,
        "collection" to R.string.collection_label,
        "year" to R.string.year,
        "decade" to R.string.decade,
        "added_year" to R.string.added_year,
        "release_date" to R.string.release,
        "added_date" to R.string.added_date,
        "score" to R.string.score,
        "rating" to R.string.your_rating,
        "watched" to R.string.watched,
        "unmatched" to R.string.unmatched,
        "duplicates" to R.string.duplicates,
    )

private fun type(field: String) =
    when (field) {
        "watched",
        "unmatched",
        "duplicates" -> "flag"
        "year",
        "decade",
        "added_year" -> "year"
        "added_date",
        "release_date" -> "date"
        "score",
        "rating" -> field
        else -> "text"
    }

internal data class FilterRule(
    val field: String = "title",
    val op: String = "eq",
    val value: String = "",
    val other: String = "",
) {
    fun payload(): Obj? {
        if (other.isNotEmpty())
            return if (other != field && type(other) == type(field))
                json("field" to field, "op" to op, "other" to other)
            else null
        val v: Any =
            when (type(field)) {
                "year" ->
                    value.toIntOrNull()?.takeIf {
                        it in 1..9999 && (field != "decade" || it % 10 == 0)
                    }
                "score" -> value.toIntOrNull()?.takeIf { it in 0..100 }
                "rating" -> value.toIntOrNull()?.takeIf { it in 1..5 }
                "flag" -> value != "false"
                "date" -> runCatching { java.time.LocalDate.parse(value).toString() }.getOrNull()
                else -> value.trim().takeIf { it.isNotBlank() }
            } ?: return null
        return json("field" to field, "op" to op, "value" to v)
    }
}

@Composable
private fun OptionsField(labels: List<String>, index: Int, choose: (Int) -> Unit) {
    ChoiceMenu(
        labels[index],
        null,
        labels.mapIndexed { i, s -> i to s },
        index,
        field = true,
        menuWidth = 220.dp,
        choose = choose,
    )
}

@Composable
internal fun AdvancedFilters(current: String, close: () -> Unit, apply: (String) -> Unit) {
    val group = remember {
        if (current.isBlank()) null else Json.parseToJsonElement(current).jsonObject
    }
    var mode by remember { mutableIntStateOf(if (group?.str("mode") == "or") 1 else 0) }
    val rules = remember {
        mutableStateListOf<FilterRule>().apply {
            addAll(
                group?.list("rules").orEmpty().map {
                    FilterRule(it.str("field"), it.str("op"), it.str("value"), it.str("other"))
                }
            )
            if (isEmpty()) add(FilterRule())
        }
    }
    var invalid by remember { mutableStateOf(false) }
    Dialog(
        onDismissRequest = close,
        properties = androidx.compose.ui.window.DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Column(
            Modifier.width(740.dp).fillMaxHeight(.9f).background(Panel, Corners).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            FlowRow(
                itemVerticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Text(tr(R.string.advanced), fontSize = 19.sp)
                OptionsField(listOf(tr(R.string.match_all), tr(R.string.match_any)), mode) {
                    mode = it
                }
                if (rules.size < 20)
                    CatalogueButton(tr(R.string.add_rule), icon = Glyph.Plus) {
                        rules.add(FilterRule())
                    }
            }
            LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                items(rules.size) { i ->
                    val rule = rules[i]
                    val kind = type(rule.field)
                    val operators = linkedMapOf("eq" to "=", "ne" to "≠")
                    if (kind == "text")
                        operators.putAll(
                            mapOf(
                                "contains" to tr(R.string.contains),
                                "excludes" to tr(R.string.excludes),
                                "starts" to tr(R.string.starts),
                                "ends" to tr(R.string.ends),
                            )
                        )
                    else if (kind != "flag")
                        operators.putAll(
                            mapOf("lt" to "<", "lte" to "≤", "gt" to ">", "gte" to "≥")
                        )
                    val other = fields.keys.filter { it != rule.field && type(it) == kind }
                    FlowRow(
                        itemVerticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        OptionsField(
                            fields.values.map { tr(it) },
                            fields.keys.indexOf(rule.field),
                        ) {
                            rules[i] = FilterRule(fields.keys.elementAt(it))
                        }
                        OptionsField(operators.values.toList(), operators.keys.indexOf(rule.op)) {
                            rules[i] = rule.copy(op = operators.keys.elementAt(it))
                        }
                        if (other.isNotEmpty())
                            OptionsField(
                                listOf(tr(R.string.value_label)) +
                                    other.map { tr(fields.getValue(it)) },
                                other.indexOf(rule.other) + 1,
                            ) {
                                rules[i] = rule.copy(other = other.getOrNull(it - 1).orEmpty())
                            }
                        if (rule.other.isBlank()) {
                            if (kind == "flag")
                                OptionsField(
                                    listOf(tr(R.string.yes_label), tr(R.string.no_label)),
                                    if (rule.value == "false") 1 else 0,
                                ) {
                                    rules[i] = rule.copy(value = (it == 0).toString())
                                }
                            else
                                OutlinedTextField(
                                    rule.value,
                                    { rules[i] = rule.copy(value = it.take(250)) },
                                    (if (mobile()) Modifier.fillMaxWidth() else Modifier.weight(1f))
                                        .remoteInput(),
                                    singleLine = true,
                                    isError = invalid && rule.payload() == null,
                                    placeholder = {
                                        Text(
                                            if (kind == "date") "YYYY-MM-DD"
                                            else tr(R.string.value_label)
                                        )
                                    },
                                )
                        }
                        if (rules.size > 1)
                            CatalogueButton(
                                tr(R.string.remove_rule),
                                icon = Glyph.Minus,
                                iconOnly = true,
                            ) {
                                rules.removeAt(i)
                            }
                    }
                }
            }
            FlowRow(
                itemVerticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                if (invalid) Text(tr(R.string.invalid_value), color = Muted)
                CatalogueButton(tr(R.string.cancel)) { close() }
                CatalogueButton(tr(R.string.apply_filters), primary = true) {
                    val data = rules.mapNotNull { it.payload() }
                    invalid = data.size != rules.size
                    if (!invalid)
                        apply(
                            json(
                                    "mode" to if (mode == 0) "and" else "or",
                                    "rules" to JsonArray(data),
                                )
                                .toString()
                        )
                }
            }
        }
    }
}

internal fun Obj.rowCriteria(): String {
    val criteria = obj("browse")?.obj("catalogue") ?: return "&row_id=" + int("playlist_id")
    return buildString {
        for ((field, value) in criteria) {
            if (value == JsonNull) continue
            val entries = if (value is JsonArray) value else listOf(value)
            for (entry in entries) {
                val text = if (entry is JsonPrimitive) entry.content else entry.toString()
                append("&" + encode(field) + "=" + encode(text))
            }
        }
    }
}
