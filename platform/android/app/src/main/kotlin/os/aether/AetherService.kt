package os.aether

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.os.Binder
import android.os.IBinder
import android.util.Log

/**
 * AETHER system service.
 *
 * This is a reference skeleton: it defines the Binder surface and lifecycle,
 * and delegates the actual runtime to the native daemon (`aetherd`) through
 * JNI. It is not built in CI.
 *
 * Security notes:
 *  - the service runs in its own SELinux domain (`aether`);
 *  - callers are checked against an allow-list before dispatch;
 *  - the native ring verifies every frame MAC before the payload is read;
 *  - the service never executes shell strings from a request.
 */
class AetherService : Service() {

    private external fun nativeStart(dataDir: String, sandboxDir: String): Boolean
    private external fun nativeAsk(text: String, approve: Boolean): String
    private external fun nativeStatus(): String
    private external fun nativeHealth(): String
    private external fun nativeExportState(): ByteArray
    private external fun nativeImportState(bundle: ByteArray): Boolean
    private external fun nativeStop()

    private var started = false

    private val binder = object : IAetherService.Stub() {
        override fun ask(text: String, approve: Boolean): String {
            requireAllowedCaller()
            return nativeAsk(text, approve)
        }

        override fun status(): String {
            requireAllowedCaller()
            return nativeStatus()
        }

        override fun health(): String = nativeHealth()

        override fun exportState(): ByteArray {
            requireAllowedCaller()
            return nativeExportState()
        }

        override fun importState(bundle: ByteArray) {
            requireAllowedCaller()
            check(nativeImportState(bundle)) { "state bundle rejected" }
        }

        override fun version(): String = BuildConfig.AETHER_VERSION
    }

    override fun onCreate() {
        super.onCreate()
        startForeground(NOTIFICATION_ID, buildNotification())
        val data = filesDir.absolutePath
        val sandbox = "${data}/sandbox"
        started = nativeStart(data, sandbox)
        Log.i(TAG, "runtime started=$started version=${BuildConfig.AETHER_VERSION}")
    }

    override fun onBind(intent: Intent?): IBinder = binder

    override fun onDestroy() {
        if (started) {
            nativeStop()
            started = false
        }
        super.onDestroy()
    }

    private fun requireAllowedCaller() {
        val uid = Binder.getCallingUid()
        if (!CallerPolicy.isAllowed(uid)) {
            throw SecurityException("caller uid $uid is not allowed to use AETHER")
        }
    }

    private fun buildNotification(): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        val channel = NotificationChannel(
            CHANNEL_ID,
            getString(R.string.aether_channel),
            NotificationManager.IMPORTANCE_LOW,
        )
        manager.createNotificationChannel(channel)
        return Notification.Builder(this, CHANNEL_ID)
            .setContentTitle(getString(R.string.aether_running))
            .setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setOngoing(true)
            .build()
    }

    companion object {
        private const val TAG = "AetherService"
        private const val CHANNEL_ID = "aether"
        private const val NOTIFICATION_ID = 4242

        init {
            System.loadLibrary("aether_jni")
        }
    }
}

/** Allow-list of UIDs permitted to call the service. Replace with a signed config. */
object CallerPolicy {
    private val allowed = setOf(android.os.Process.SYSTEM_UID, 1000)
    fun isAllowed(uid: Int): Boolean = uid in allowed || uid == android.os.Process.myUid()
}
