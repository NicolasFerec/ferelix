package com.ferelix.tv

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.callbackFlow

@Suppress("DEPRECATION")
fun discover(context: Context) =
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
