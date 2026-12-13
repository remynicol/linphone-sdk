package org.linphone.qualification

import android.os.Bundle
import android.os.SystemClock
import androidx.lifecycle.LiveData
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.ViewModelStore
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.linphone.LinphoneApplication.Companion.coreContext
import org.linphone.LinphoneApplication.Companion.corePreferences
import org.linphone.core.Call
import org.linphone.core.Core
import org.linphone.core.Factory
import org.linphone.core.MediaEncryption
import org.linphone.ui.call.viewmodel.CurrentCallViewModel
import org.linphone.ui.main.settings.viewmodel.SettingsViewModel
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.*

@RunWith(AndroidJUnit4::class)
class RecordingAcceptance {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context = instrumentation.targetContext
    private val variant = InstrumentationRegistry.getArguments().getString("variant").orEmpty()
    private val stereoMode = InstrumentationRegistry.getArguments().getString("stereoMode").orEmpty()
    private val folder = File(context.filesDir, "recording-qualification").apply { mkdirs() }
    private var tick = false

    private fun <T> onCore(f: (Core) -> T): T {
        val latch = CountDownLatch(1)
        var r: Result<T>? = null
        coreContext.postOnCoreThread {
            r = runCatching { f(it) }
            latch.countDown()
        }
        check(latch.await(10, TimeUnit.SECONDS)) { "No Linphone app core thread response" }
        return checkNotNull(r).getOrThrow()
    }

    private fun <T> onMain(f: () -> T): T {
        var r: Result<T>? = null
        instrumentation.runOnMainSync { r = runCatching(f) }
        return checkNotNull(r).getOrThrow()
    }

    private fun waitFor(label: String, timeoutMillis: Long = 20_000L, predicate: () -> Boolean) {
        val end = SystemClock.elapsedRealtime() + timeoutMillis
        while (SystemClock.elapsedRealtime() < end) {
            if (predicate()) return
            SystemClock.sleep(120L)
        }
        fail("Timed out: " + label)
    }

    private fun tone(name: String, frequency: Double): File {
        val samples = 16000 * 15
        val b = ByteBuffer.allocate(44 + samples * 2).order(ByteOrder.LITTLE_ENDIAN)
        b.put("RIFF".toByteArray()).putInt(36 + samples * 2).put("WAVEfmt ".toByteArray())
        b.putInt(16).putShort(1.toShort()).putShort(1.toShort()).putInt(16000)
        b.putInt(32000).putShort(2.toShort()).putShort(16.toShort())
        b.put("data".toByteArray()).putInt(samples * 2)
        repeat(samples) { b.putShort((6000.0 * sin(2 * PI * frequency * it / 16000)).toInt().toShort()) }
        return File(folder, name).apply { writeBytes(b.array()) }
    }

    private fun iteratePeer(peer: Core) {
        if (!tick) return
        peer.iterate()
        coreContext.postOnCoreThreadDelayed({ iteratePeer(peer) }, 20)
    }

    private fun stateIs(call: Call?, state: String) = call?.state?.name == state

    private fun launchLoopback(peer: Core, port: Int, name: String): Pair<Call, Call> {
        val outgoing = onCore { app ->
            check(app.accountList.isEmpty())
            val f = Factory.instance()
            val dest = checkNotNull(f.createAddress("sip:qualification@127.0.0.1:" + port + ";transport=udp"))
            val params = checkNotNull(app.createCallParams(null))
            params.mediaEncryption = MediaEncryption.None
            params.isVideoEnabled = false
            // Use the app dial entry point, including its normal recording filename policy.
            coreContext.startCall(dest, params, skipNetworkReachabilityTest = true)
            checkNotNull(app.currentCall ?: app.calls.firstOrNull())
        }
        waitFor("SIP INVITE reaches the internal peer") {
            onCore { stateIs(peer.currentCall ?: peer.calls.firstOrNull(), "IncomingReceived") }
        }
        val incoming = onCore {
            val call = checkNotNull(peer.currentCall ?: peer.calls.firstOrNull())
            val params = checkNotNull(peer.createCallParams(call))
            params.mediaEncryption = MediaEncryption.None
            params.isVideoEnabled = false
            check(call.acceptWithParams(params) == 0)
            call
        }
        var states = ""
        try {
            waitFor("both SIP streams running for " + name) {
                val pair = onCore { outgoing.state.name to incoming.state.name }
                val status = pair.toString()
                if (status != states) {
                    states = status
                    instrumentation.sendStatus(0, Bundle().apply {
                        putString("stream", "QUALIFICATION SIP " + name + " " + status + "\n")
                    })
                }
                pair.first == "StreamsRunning" && pair.second == "StreamsRunning"
            }
        } catch (e: AssertionError) {
            throw AssertionError(e.message + "; last app/peer states " + states, e)
        }
        return outgoing to incoming
    }

    private fun recorderCommand(model: CurrentCallViewModel) = onMain { model.toggleRecording() }

    private fun exactCurrentRecording(call: Call): File = onCore {
        File(checkNotNull(call.params.recordFile)).apply { check(extension == "mkv") }
    }

    private fun closeCall(local: Call, name: String): File {
        val f = exactCurrentRecording(local)
        onCore { local.terminate() }
        waitFor("SIP dialog released: " + name) { onCore { it.callsNb == 0 } }
        waitFor("nonempty app recording file: " + name) { f.length() > 1024L }
        val completedLength = f.length()
        val completedMtime = f.lastModified()
        repeat(3) {
            SystemClock.sleep(250)
            check(f.length() == completedLength && f.lastModified() == completedMtime) {
                "App recording changed after call release: " + name
            }
        }
        val copy = f.copyTo(File(folder, name + ".mkv"), overwrite = true)
        check(copy.length() == completedLength && f.length() == completedLength && f.lastModified() == completedMtime) {
            "Incomplete or unstable recording copy: " + name
        }
        return copy
    }

    private fun report(name: String, file: File) {
        instrumentation.sendStatus(0, Bundle().apply {
            putString("stream", "QUALIFICATION " + name + " " + file.name + " " + file.length() + " bytes\n")
        })
    }

    @Test
    fun recordsRealLoopbackCallsThroughApplication() {
        check(variant == "recorder" || (variant == "stereo" && stereoMode in listOf("on", "off")))
        val near = tone("local.wav", 440.0)
        val far = tone("remote.wav", 1000.0)
        waitFor("app core On") { runCatching { onCore { it.globalState.name == "On" } }.getOrDefault(false) }
        val store = ViewModelStore()
        val provider = onMain { ViewModelProvider(store, ViewModelProvider.NewInstanceFactory()) }
        val peerAndPort = onCore { app ->
            val f = Factory.instance()
            check(app.accountList.isEmpty()) { "Test requires an isolated accountless app" }
            corePreferences.automaticallyStartCallRecording = variant == "stereo"
            corePreferences.callRecordingUseSmffFormat = false
            if (variant == "stereo") corePreferences.config.setBool("sound", "recording_separate_channels", false)
            app.setUseFiles(true)
            app.playFile = near.absolutePath
            // Ephemeral local UDP listening transport; UDP SIP destinations stay loopback.
            val appPorts = app.transports
            appPorts.udpPort = -1
            appPorts.tcpPort = 0
            appPorts.tlsPort = 0
            app.transports = appPorts
            val peer = checkNotNull(f.createCore(null, null, context))
            peer.isAutoIterateEnabled = false
            peer.setUseFiles(true)
            peer.playFile = far.absolutePath
            val ports = peer.transports
            ports.udpPort = -1
            ports.tcpPort = 0
            ports.tlsPort = 0
            peer.transports = ports
            check(peer.start() == 0)
            tick = true
            iteratePeer(peer)
            peer to peer.transportsUsed.udpPort.also { check(it > 0) }
        }
        val (peer, port) = peerAndPort
        try {
            if (variant == "stereo") {
                val settings = onMain { provider[SettingsViewModel::class.java] }
                val preference = onMain {
                    settings.javaClass.getMethod("getSeparateCallRecordingChannels").invoke(settings) as LiveData<*>
                }
                waitFor("stereo setting initially off") { onMain { preference.value == false } }
                val stereo = stereoMode == "on"
                if (stereo) {
                    onMain {
                        settings.javaClass.getMethod("toggleSeparateCallRecordingChannels").invoke(settings)
                    }
                    waitFor("stereo preference persisted in app core config") {
                        onCore { corePreferences.config.getBool("sound", "recording_separate_channels", false) } &&
                            onMain { preference.value == true }
                    }
                }
                val name = if (stereo) "stereo" else "mono"
                val (local, _) = launchLoopback(peer, port, name)
                val model = onMain { provider[CurrentCallViewModel::class.java] }
                waitFor("recording control enabled") { onMain { model.isRecordingEnabled.value == true } }
                waitFor("native automatic trigger starts the recorder and app indicator") {
                    onCore { Call::class.java.getMethod("isLocalRecordingActive").invoke(local) == true } &&
                       onMain { model.isRecording.value == true }
                }
                SystemClock.sleep(3000)
                recorderCommand(model)
                waitFor("manual command stops auto-started recorder") {
                    onCore { Call::class.java.getMethod("isLocalRecordingActive").invoke(local) == false } &&
                       onMain { model.isRecording.value == false }
                }
                report(name, closeCall(local, name))
            } else {
                val (local, _) = launchLoopback(peer, port, "indicator")
                val model = onMain { provider[CurrentCallViewModel::class.java] }
                waitFor("indicator initially off and command enabled") {
                    onMain { model.isRecordingEnabled.value == true && model.isRecording.value == false }
                }
                recorderCommand(model)
                waitFor("manual command starts native recorder and app indicator") {
                    onCore { Call::class.java.getMethod("isLocalRecordingActive").invoke(local) == true } &&
                       onMain { model.isRecording.value == true }
                }
                SystemClock.sleep(2300)
                recorderCommand(model)
                waitFor("manual command stops native recorder and app indicator") {
                    onCore { Call::class.java.getMethod("isLocalRecordingActive").invoke(local) == false } &&
                       onMain { model.isRecording.value == false }
                }
                recorderCommand(model)
                waitFor("manual command starts recorder again") {
                    onCore { Call::class.java.getMethod("isLocalRecordingActive").invoke(local) == true } &&
                       onMain { model.isRecording.value == true }
                }
                SystemClock.sleep(2000)
                recorderCommand(model)
                waitFor("manual command returns app indicator to off") { onMain { model.isRecording.value == false } }
                report("indicator", closeCall(local, "indicator"))
            }
        } finally {
            onMain { store.clear() }
            onCore { app ->
                app.terminateAllCalls()
                tick = false
                peer.stop()
            }
        }
    }
}
