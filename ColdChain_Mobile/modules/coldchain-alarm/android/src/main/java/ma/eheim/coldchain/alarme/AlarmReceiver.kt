package ma.eheim.coldchain.alarme

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Bouton « couper 20 min » de la notification, et réveil programmé à la fin de ces 20 minutes. */
class AlarmReceiver : BroadcastReceiver() {
  override fun onReceive(context: Context, intent: Intent) {
    val app = context.applicationContext
    if (intent.action == RESUME) return Alarm.resume(app)
    val payload = Payload.from(intent)
    Alarm.silence(app, payload)
    val pending = goAsync()
    Thread { Alarm.receipt(app, payload, "seen"); pending.finish() }.start()
  }

  companion object {
    const val SILENCE = "ma.eheim.coldchain.alarme.COUPER"
    const val RESUME = "ma.eheim.coldchain.alarme.REPRENDRE"
  }
}
