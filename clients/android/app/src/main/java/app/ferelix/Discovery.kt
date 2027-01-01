package app.ferelix

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.Inet4Address
import java.net.InetAddress
import java.net.SocketTimeoutException
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.merge
import kotlinx.coroutines.isActive
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonPrimitive

@Suppress("DEPRECATION")
private fun mdns(context: Context) =
    callbackFlow<Pair<String, String>> {
        val manager = context.getSystemService(NsdManager::class.java)
        val listener =
            object : NsdManager.DiscoveryListener {
                override fun onDiscoveryStarted(type: String) {}

                override fun onDiscoveryStopped(type: String) {}

                override fun onStartDiscoveryFailed(type: String, error: Int) {
                    close()
                }

                override fun onStopDiscoveryFailed(type: String, error: Int) {}

                override fun onServiceLost(service: NsdServiceInfo) {
                    trySend(service.serviceName to "")
                }

                override fun onServiceFound(service: NsdServiceInfo) {
                    manager.resolveService(
                        service,
                        object : NsdManager.ResolveListener {
                            override fun onResolveFailed(info: NsdServiceInfo, error: Int) {}

                            override fun onServiceResolved(info: NsdServiceInfo) {
                                val host = info.host?.hostAddress ?: return
                                trySend(info.serviceName to "http://$host:${info.port}")
                            }
                        },
                    )
                }
            }
        runCatching {
                manager.discoverServices("_ferelix._tcp.", NsdManager.PROTOCOL_DNS_SD, listener)
            }
            .onFailure { close() }
        awaitClose { runCatching { manager.stopServiceDiscovery(listener) } }
    }

internal const val DISCOVERY_PORT = 45821

internal fun discoveryUrl(data: String, nonce: String, sender: InetAddress): String? {
    if (sender !is Inet4Address || !(sender.isSiteLocalAddress || sender.isLinkLocalAddress)) return null
    val reply = runCatching { Json.parseToJsonElement(data) as? Obj }.getOrNull() ?: return null
    if (reply["ferelix"] != JsonPrimitive(1) || reply.str("nonce") != nonce) return null
    if ("url" in reply) {
        val url = reply.str("url")
        if ("port" in reply || !url.startsWith("https://") || url.length > 512) return null
        return runCatching { normalizeServer(url) }.getOrNull()?.takeIf { it == url }
    }
    val port = reply.int("port")?.takeIf { it in 1..65535 } ?: return null
    return "http://${sender.hostAddress}:$port"
}

// Only listen while the server picker is visible. A reply is a suggestion, never a login.
private fun udpDiscovery() =
    flow {
        val visible = mutableSetOf<String>()
        while (currentCoroutineContext().isActive) {
            val found = mutableSetOf<String>()
            try {
                DatagramSocket().use { socket ->
                    socket.broadcast = true
                    socket.soTimeout = 300
                    val broadcast = InetAddress.getByName("255.255.255.255")
                    val nonce = UUID.randomUUID().toString().replace("-", "")
                    val query = "FERELIX/1 $nonce".toByteArray()
                    val buffer = ByteArray(1024)
                    repeat(3) {
                        currentCoroutineContext().ensureActive()
                        socket.send(DatagramPacket(query, query.size, broadcast, DISCOVERY_PORT))
                        val end = System.nanoTime() + 800_000_000L
                        while (currentCoroutineContext().isActive && System.nanoTime() < end) {
                            val packet = DatagramPacket(buffer, buffer.size)
                            try {
                                socket.receive(packet)
                            } catch (_: SocketTimeoutException) {
                                continue
                            }
                            if (packet.port != DISCOVERY_PORT || packet.length == buffer.size) continue
                            val data = String(buffer, 0, packet.length, Charsets.UTF_8)
                            val url = discoveryUrl(data, nonce, packet.address) ?: continue
                            if (found.size < 32 && found.add(url) && url !in visible) emit(url to url)
                        }
                    }
                }
            } catch (_: IOException) {
                // Wi-Fi may not be connected yet. Manual entry and mDNS stay available.
            } catch (_: SecurityException) {
                return@flow
            }
            for (url in visible - found) emit(url to "")
            visible.clear()
            visible.addAll(found)
            delay(10_000)
        }
    }.flowOn(Dispatchers.IO)

fun discover(context: Context) =
    flow {
        val sources = mutableMapOf<String, String>()
        merge(mdns(context), udpDiscovery()).collect { (name, url) ->
            val previous = sources.remove(name)
            if (previous != null && previous != url && previous !in sources.values) emit(previous to "")
            if (url.isNotEmpty()) {
                sources[name] = url
                emit(url to url)
            }
        }
    }
