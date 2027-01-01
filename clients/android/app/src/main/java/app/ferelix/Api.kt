package app.ferelix

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import java.io.IOException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.*
import okhttp3.*
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody

typealias Obj = JsonObject

fun Obj.str(key: String) = (get(key) as? JsonPrimitive)?.contentOrNull.orEmpty()

fun Obj.int(key: String) = str(key).toIntOrNull()

fun Obj.num(key: String) = str(key).toDoubleOrNull() ?: 0.0

fun Obj.list(key: String) = (get(key) as? JsonArray)?.filterIsInstance<Obj>().orEmpty()

fun Obj.obj(key: String) = get(key) as? Obj

fun json(vararg entries: Pair<String, Any?>) = buildJsonObject {
    for ((key, value) in entries) when (value) {
        null -> continue
        is JsonElement -> put(key, value)
        is Boolean -> put(key, value)
        is Number -> put(key, value)
        else -> put(key, value.toString())
    }
}

internal fun Obj.ratingPath() = "profile/ratings/${requireNotNull(int("id"))}"

// The API distinguishes clearing a rating (explicit null) from omitting the field.
internal fun ratingPayload(stars: Int?) =
    json("stars" to (stars?.takeIf { it > 0 }?.let { JsonPrimitive(it) } ?: JsonNull))

fun normalizeServer(input: String): String {
    val raw = input.trim().trimEnd('/')
    val url = (if ("://" in raw) raw else "https://$raw").toHttpUrl()
    require(
        url.username.isEmpty() &&
            url.password.isEmpty() &&
            url.query == null &&
            url.fragment == null
    )
    return url.toString().trimEnd('/')
}

private val Context.sessionStore by preferencesDataStore("session")
private val saved = stringPreferencesKey("credentials")
private const val alias = "ferelix.session"

private fun key(): SecretKey {
    val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    return store.getKey(alias, null) as? SecretKey
        ?: KeyGenerator.getInstance("AES", "AndroidKeyStore").run {
            init(
                KeyGenParameterSpec.Builder(
                        alias,
                        KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
                    )
                    .setBlockModes("GCM")
                    .setEncryptionPaddings("NoPadding")
                    .build()
            )
            generateKey()
        }
}

class HttpFailure(val status: Int) : IOException("HTTP $status")

// A Direct Play range can stay open for the entire film. Retain the socket idle timeout.
internal fun OkHttpClient.forPlayback(): OkHttpClient =
    newBuilder().callTimeout(0, java.util.concurrent.TimeUnit.MILLISECONDS).build()

// Cold hardware probing can exceed OkHttp's 10s idle timeout. HLS playlist readiness
// may itself wait 15s on the server. Keep the overall request deadline bounded.
internal fun OkHttpClient.forStreamStartup(): OkHttpClient =
    newBuilder().readTimeout(40, java.util.concurrent.TimeUnit.SECONDS).build()

// Called on Dispatchers.IO. Cancellation of a composition (new search, new
// filter, navigation) must also stop the underlying blocking GET. Never cancel
// token rotations, playback starts or writes after they have been sent.
internal suspend fun Call.readJson(): JsonElement {
    fun read() =
        execute().use {
            if (!it.isSuccessful) throw HttpFailure(it.code)
            Json.parseToJsonElement(it.body?.string().orEmpty().ifBlank { "null" })
        }
    if (request().method != "GET") return read()
    return suspendCancellableCoroutine { result ->
        result.invokeOnCancellation { cancel() }
        result.resumeWith(runCatching { read() })
    }
}

class Api(
    val context: Context,
    val server: String,
    internal val sessionId: String = java.util.UUID.randomUUID().toString(),
) {
    internal var playbackClosing: Job? = null
    internal var warm: WarmPlayback? = null
    internal var catalogueRevision by androidx.compose.runtime.mutableIntStateOf(0)
    internal var watchlistRevision by androidx.compose.runtime.mutableIntStateOf(0)
    internal var lastRecommendations: LibrarySnapshot? = null
    private var previews: PreviewHistory? = null
    internal fun previewHistory(): PreviewHistory {
        val revision = catalogueRevision
        val locale = language
        return previews?.takeIf { it.revision == revision && it.locale == locale }
            ?: PreviewHistory(revision, locale).also { previews = it }
    }
    internal val homeCache by lazy {
        HomeCache(
            java.io.File(context.cacheDir, "home-$sessionId.json"),
            context.resources.configuration.locales.toLanguageTags(),
        )
    }
    val http =
        OkHttpClient.Builder()
            .callTimeout(45, java.util.concurrent.TimeUnit.SECONDS)
            .followRedirects(false)
            .followSslRedirects(false)
            .build()
    internal val startup = http.forStreamStartup()
    private val lock = Mutex()
    @Volatile private var access = ""
    private var refresh = ""
    var autoplay = true
    var expired by androidx.compose.runtime.mutableStateOf(false)
    private var closed = false
    var identity by androidx.compose.runtime.mutableStateOf<Obj?>(null)
        private set

    private val storageKey = stringPreferencesKey("account.$sessionId")

    private var position = -1

    companion object {
        private fun decode(encoded: String): Obj? =
            runCatching {
                    val data = Base64.decode(encoded, Base64.NO_WRAP)
                    val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                    cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, data, 0, 12))
                    Json.parseToJsonElement(String(cipher.doFinal(data, 12, data.size - 12)))
                        .jsonObject
                }
                .getOrNull()

        private fun records(prefs: androidx.datastore.preferences.core.Preferences) =
            prefs.asMap().mapNotNull { (pref, value) ->
                if (pref != saved && !pref.name.startsWith("account.")) return@mapNotNull null
                decode(value as String)
            }

        suspend fun restoreAll(context: Context): List<Api> =
            withContext(Dispatchers.IO) {
                records(context.sessionStore.data.first())
                    .mapIndexed { index, obj ->
                        Api(
                                context,
                                obj.str("url"),
                                obj.str("session").ifBlank {
                                    java.util.UUID.randomUUID().toString()
                                },
                            )
                            .apply {
                                refresh = obj.str("refresh")
                                identity = obj.obj("user")
                                position = obj.int("position") ?: index
                            }
                    }
                    .sortedBy { it.position }
            }
    }

    suspend fun accept(tokens: Obj) =
        withContext(Dispatchers.IO) {
            check(!closed)
            val next = tokens.str("refresh_token")
            require(next.isNotEmpty())
            context.sessionStore.edit { prefs ->
                if (position < 0) {
                    val stored = records(prefs)
                    val id = requireNotNull(tokens.obj("user")?.int("id"))
                    val ids = stored.map { it.obj("user")?.int("id") }
                    val positions = stored.mapIndexed { i, item -> item.int("position") ?: i }
                    position = accountPosition(ids, positions, id)
                }
                val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                cipher.init(Cipher.ENCRYPT_MODE, key())
                val encrypted =
                    cipher.iv +
                        cipher.doFinal(
                            json(
                                    "url" to server,
                                    "refresh" to next,
                                    "session" to sessionId,
                                    "position" to position,
                                    "user" to tokens.obj("user"),
                                )
                                .toString()
                                .toByteArray()
                        )
                prefs.remove(saved)
                prefs[storageKey] = Base64.encodeToString(encrypted, Base64.NO_WRAP)
            }
            refresh = next
            access = tokens.str("access_token")
            identity = tokens.obj("user")
            autoplay = tokens.obj("user")?.str("autoplay_next_episode") != "false"
        }

    suspend fun logout(): Boolean =
        lock.withLock {
            if (closed) return@withLock true
            // Keep refresh rotation and revocation serialized. A retry must send the new token.
            suspend fun revoke() =
                withContext(Dispatchers.IO) {
                    request("auth/logout", "POST", json("refresh_token" to refresh), access)
                }
            try {
                if (access.isEmpty()) rotate()
                try {
                    revoke()
                } catch (e: HttpFailure) {
                    if (e.status != 401) throw e
                    rotate()
                    revoke()
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (!expired) return@withLock false
            }
            forgetLocal()
            true
        }

    internal suspend fun forgetLocal() {
        closed = true
        context.sessionStore.edit { it.remove(storageKey) }
        lastRecommendations = null
        homeCache.clear()
        access = ""
        refresh = ""
    }

    private suspend fun request(
        path: String,
        method: String,
        body: Obj?,
        token: String,
    ): JsonElement {
        val req =
            Request.Builder()
                .url("$server/api/v1/$path")
                .header("Accept-Language", language)
                .header("User-Agent", "Ferelix ${context.platformName}/${android.os.Build.VERSION.RELEASE}")
                .method(method, body?.toString()?.toRequestBody("application/json".toMediaType()))
        if (token.isNotEmpty()) req.header("Authorization", "Bearer $token")
        val client =
            if (path.startsWith("start-stream/") || path.startsWith("playback-info/")) startup
            else http
        return client.newCall(req.build()).readJson()
    }

    suspend fun setupComplete(): Boolean =
        withContext(Dispatchers.IO) {
            val request = Request.Builder().url("$server/api/v1/setup/status").build()
            val call = http.newCall(request)
            call.timeout().timeout(8, java.util.concurrent.TimeUnit.SECONDS)
            when (call.readJson().jsonObject["setup_complete"]) {
                JsonPrimitive(true) -> true
                JsonPrimitive(false) -> false
                else -> throw IOException("Invalid setup status")
            }
        }

    suspend fun publicPost(path: String, body: Obj) =
        withContext(Dispatchers.IO) { request(path, "POST", body, "") }

    private suspend fun rotate() =
        withContext(NonCancellable + Dispatchers.IO) {
            try {
                accept(publicPost("auth/refresh", json("refresh_token" to refresh)).jsonObject)
            } catch (e: HttpFailure) {
                // An unconfigured instance can reject every token during a server restore.
                if (e.status == 401 && setupComplete()) {
                    context.sessionStore.edit {
                        it.remove(storageKey)
                        it.remove(saved)
                    }
                    expired = true
                    lastRecommendations = null
                    homeCache.clear()
                }
                throw e
            }
        }

    private suspend fun renew(old: String) =
        lock.withLock { if (old == access && !closed) rotate() }

    internal suspend fun ensureAccess() {
        if (access.isEmpty()) renew("")
    }

    suspend fun call(
        path: String,
        body: Obj? = null,
        method: String = if (body == null) "GET" else "POST",
    ): JsonElement =
        withContext(Dispatchers.IO) {
            ensureAccess()
            val token = access
            try {
                request(path, method, body, token)
            } catch (e: HttpFailure) {
                if (e.status != 401) throw e
                renew(token)
                request(path, method, body, access)
            }
        }

    suspend fun rows(path: String) = call(path).jsonArray.filterIsInstance<Obj>()

    suspend fun get(path: String) = call(path).jsonObject

    fun image(path: String): String? {
        if (!path.startsWith("/api/v1/")) return null
        return (server + path)
            .toHttpUrl()
            .newBuilder()
            .setQueryParameter("api_key", access)
            .build()
            .toString()
    }
}
