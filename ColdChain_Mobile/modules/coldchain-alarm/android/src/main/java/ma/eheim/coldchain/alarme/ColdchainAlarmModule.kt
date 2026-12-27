package ma.eheim.coldchain.alarme

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class ColdchainAlarmModule : Module() {
  private val context: Context get() = appContext.reactContext ?: throw Exceptions.ReactContextLost()

  override fun definition() = ModuleDefinition {
    Name("ColdchainAlarm")

    /** Adresse du serveur, pour confirmer la réception même application fermée. Vide à la déconnexion. */
    Function("configure") { server: String ->
      Alarm.prefs(context).edit().putString("server", server).apply()
    }

    Function("start") { incident: Int, round: Int, receipt: String, text: String ->
      Alarm.trigger(context, Payload(false, "ALARME Cold Chain • incident #$incident", text, incident, round, receipt))
    }

    Function("test") {
      Alarm.trigger(context, Payload(true, "TEST alarme Cold Chain", "Alarme d'essai : elle s'arrête seule après 30 secondes."))
    }

    /** Incident terminé ou déconnexion. */
    Function("stop") { Alarm.forgetSilence(context); Alarm.stop(context) }

    /** Coupe la sonnerie de ce téléphone pendant 20 minutes ; renvoie l'heure de reprise. */
    Function("silence") { incident: Int, round: Int, receipt: String, text: String ->
      Alarm.silence(context, Payload(false, "ALARME Cold Chain • incident #$incident", text, incident, round, receipt)).toDouble()
    }

    Function("silencedUntil") { incident: Int -> Alarm.silencedUntil(context, incident).toDouble() }

    Function("status") {
      val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
      mapOf(
        "fullScreen" to (Build.VERSION.SDK_INT < 34 || Alarm.manager(context).canUseFullScreenIntent()),
        "battery" to power.isIgnoringBatteryOptimizations(context.packageName),
        "tested" to Alarm.prefs(context).getLong("tested", 0).toDouble()
      )
    }

    Function("openFullScreenSettings") {
      if (Build.VERSION.SDK_INT >= 34) open(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT)
    }

    Function("openBatterySettings") { @SuppressLint("BatteryLife") open(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS) }
  }

  private fun open(action: String) =
    context.startActivity(Intent(action, Uri.parse("package:${context.packageName}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
}
