package ma.eheim.coldchain.alarme

import android.app.Notification
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioManager
import android.media.MediaPlayer
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.PowerManager
import android.os.VibrationEffect
import android.os.Vibrator
import android.util.Log

/**
 * Sonne en boucle, au volume maximal de l'alarme, jusqu'à ce que l'on coupe le son, que l'alerte soit prise en charge
 * par quelqu'un, ou au bout de 10 minutes (le serveur relance ensuite toutes les 20 minutes).
 */
class AlarmService : Service() {
  private val main = Handler(Looper.getMainLooper())
  private lateinit var thread: HandlerThread
  private lateinit var network: Handler
  private var player: MediaPlayer? = null
  private var lock: PowerManager.WakeLock? = null
  private var volume: Int? = null
  private var payload: Payload? = null
  private var received = false

  override fun onBind(intent: Intent?) = null

  override fun onCreate() {
    thread = HandlerThread("coldchain-reseau").apply { start() }
    network = Handler(thread.looper)
    lock = (getSystemService(Context.POWER_SERVICE) as PowerManager)
      .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "coldchain:alarme").apply { acquire(RING_MS + 60_000) }
  }

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent == null || intent.action == SILENCE) { Alarm.silenceFallback(this); finish(); return START_NOT_STICKY }
    val next = Payload.from(intent)
    if (next.late) foreground(Alarm.CHECK_ID, Alarm.checking(this)) else foreground(Alarm.SERVICE_ID, Alarm.notification(this, next))
    main.removeCallbacksAndMessages(null)
    network.removeCallbacksAndMessages(null)
    payload = next
    received = false
    if (next.late) network.post {   // téléphone rallumé longtemps après : l'incident est peut-être fini
      val active = Alarm.receipt(this, next, "ring")
      received = active != null
      main.post { if (payload === next) { if (active == false) finish() else ring(next) } }
    } else ring(next)
    return START_NOT_STICKY
  }

  private fun foreground(id: Int, notification: Notification) {
    if (Build.VERSION.SDK_INT >= 29) startForeground(id, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
    else startForeground(id, notification)
  }

  private fun ring(next: Payload) {
    ringing = next
    // Autre identifiant que la vérification : une notification simplement modifiée n'allumerait pas l'écran.
    if (next.late) foreground(Alarm.SERVICE_ID, Alarm.notification(this, next))
    if (next.test) Alarm.prefs(this).edit().putLong("tested", System.currentTimeMillis()).apply()
    val audio = getSystemService(Context.AUDIO_SERVICE) as AudioManager
    try {
      if (volume == null) volume = audio.getStreamVolume(AudioManager.STREAM_ALARM)
      audio.setStreamVolume(AudioManager.STREAM_ALARM, audio.getStreamMaxVolume(AudioManager.STREAM_ALARM), 0)
    } catch (e: SecurityException) { Log.w(Alarm.TAG, "Volume non modifiable (Ne pas déranger)") }
    if (player == null) player = try {
      MediaPlayer().apply {
        setAudioAttributes(Alarm.alarmAudio())
        setDataSource(this@AlarmService, Uri.parse("android.resource://$packageName/${R.raw.coldchain_alarme}"))
        isLooping = true
        prepare()
        start()
      }
    } catch (e: Exception) { Log.e(Alarm.TAG, "Son impossible", e); null }
    vibrate()
    main.postDelayed({ if (!next.test) Alarm.missed(this, next); finish() }, if (next.test) TEST_MS else RING_MS)
    if (!next.test) follow(next)
  }

  @Suppress("DEPRECATION")
  private fun vibrate() {
    val vibrator = getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
    val pattern = longArrayOf(0, 800, 400, 800, 1000)
    if (Build.VERSION.SDK_INT >= 26) vibrator.vibrate(VibrationEffect.createWaveform(pattern, 0), Alarm.alarmAudio())
    else vibrator.vibrate(pattern, 0, Alarm.alarmAudio())
  }

  /** Confirme la réception (en réessayant sans réseau), puis demande régulièrement si l'alerte est toujours active. */
  private fun follow(next: Payload) {
    network.post {
      val active = Alarm.receipt(this, next, if (received) "check" else "ring")
      if (active != null) received = true
      if (active == false) main.post { if (payload === next) finish() }
      else network.postDelayed({ follow(next) }, POLL_MS)
    }
  }

  private fun finish() {
    stopForeground(STOP_FOREGROUND_REMOVE)
    stopSelf()
  }

  override fun onDestroy() {
    ringing = null
    main.removeCallbacksAndMessages(null)
    thread.quitSafely()
    player?.release()
    @Suppress("DEPRECATION") (getSystemService(Context.VIBRATOR_SERVICE) as Vibrator).cancel()
    volume?.let {
      try { (getSystemService(Context.AUDIO_SERVICE) as AudioManager).setStreamVolume(AudioManager.STREAM_ALARM, it, 0) }
      catch (e: SecurityException) { /* réglage refusé : rien à rétablir */ }
    }
    lock?.let { if (it.isHeld) it.release() }
    onStopped?.invoke()
  }

  companion object {
    const val SILENCE = "ma.eheim.coldchain.alarme.SILENCE"
    private const val RING_MS = 10 * 60_000L
    private const val TEST_MS = 30_000L
    private const val POLL_MS = 10_000L

    @Volatile var ringing: Payload? = null
    var onStopped: (() -> Unit)? = null   // l'écran d'alarme se ferme quand la sonnerie s'arrête

    fun stop(context: Context) { context.stopService(Intent(context, AlarmService::class.java)) }
  }
}
