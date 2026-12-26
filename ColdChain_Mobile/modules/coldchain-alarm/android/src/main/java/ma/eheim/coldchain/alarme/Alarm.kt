package ma.eheim.coldchain.alarme

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.media.AudioAttributes
import android.net.Uri
import android.os.Build
import android.util.Log
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Une alerte à faire sonner. [round] est le numéro du rappel : un même rappel ne sonne qu'une fois. */
data class Payload(
  val test: Boolean,
  val heading: String,
  val text: String,
  val incident: Int = 0,
  val round: Int = 0,
  val receipt: String = "",
  val late: Boolean = false
) {
  val key get() = "$incident:$round"

  fun into(intent: Intent) = intent.putExtra("test", test).putExtra("heading", heading).putExtra("text", text)
    .putExtra("incident", incident).putExtra("round", round).putExtra("receipt", receipt).putExtra("late", late)

  companion object {
    fun from(intent: Intent) = Payload(
      intent.getBooleanExtra("test", false), intent.getStringExtra("heading").orEmpty(),
      intent.getStringExtra("text").orEmpty(), intent.getIntExtra("incident", 0),
      intent.getIntExtra("round", 0), intent.getStringExtra("receipt").orEmpty(), intent.getBooleanExtra("late", false)
    )

    /** Données d'un message push. Expo les range en JSON dans « body ». Renvoie null si ce n'est pas une alarme. */
    fun from(data: Map<String, String>, late: Boolean): Payload? = try {
      val json = data["body"]?.let { JSONObject(it) } ?: JSONObject(data)
      val kind = json.optString("kind")
      // « heading » n'existe que dans les messages destinés à la sonnerie native.
      if ((kind != "alarm" && kind != "test") || !json.has("heading")) null
      else Payload(
        kind == "test", json.getString("heading"), json.optString("text"), json.optInt("incident_id"),
        json.optInt("round"), json.optString("receipt"), late
      )
    } catch (e: org.json.JSONException) { null }
  }
}

object Alarm {
  const val TAG = "ColdchainAlarm"
  private const val RINGING = "coldchain-sonnerie"        // silencieux : le son vient du service
  private const val FALLBACK = "coldchain-secours"        // le canal sonne lui-même si le service est refusé
  private const val ENDED = "coldchain-alerte-terminee"
  const val SERVICE_ID = 7101
  private const val OTHER_ID = 7102
  const val CHECK_ID = 7103

  fun prefs(context: Context): SharedPreferences = context.getSharedPreferences("coldchain-alarm", Context.MODE_PRIVATE)

  /** Fait sonner le téléphone, application ouverte ou fermée, écran allumé ou verrouillé. */
  fun trigger(context: Context, payload: Payload) {
    synchronized(this) {
      val prefs = prefs(context)
      if (!payload.test) {
        if (prefs.getString("handled", "") == payload.key) return
        prefs.edit().putString("handled", payload.key).apply()
      }
    }
    val intent = payload.into(Intent(context, AlarmService::class.java))
    try {
      if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent) else context.startService(intent)
    } catch (e: RuntimeException) {   // Android peut refuser le service en arrière-plan : la notification sonne alors en boucle
      Log.w(TAG, "Service refusé, notification sonore", e)
      manager(context).notify(OTHER_ID, notification(context, payload, FALLBACK).also { it.flags = it.flags or Notification.FLAG_INSISTENT })
      if (!payload.test) Thread { followFallback(context, payload) }.start()
    }
  }

  /** Même suivi que le service, tant qu'Android laisse vivre l'application : accusé, puis arrêt si l'alerte est close. */
  private fun followFallback(context: Context, payload: Payload) {
    var event = "ring"
    for (attempt in 1..60) {
      if (manager(context).activeNotifications.none { it.id == OTHER_ID }) return   // son coupé par l'utilisateur
      val active = receipt(context, payload, event)
      if (active == false) return manager(context).cancel(OTHER_ID)
      if (active == true) event = "check"
      Thread.sleep(10_000)
    }
  }

  fun silenceFallback(context: Context) = manager(context).cancel(OTHER_ID)

  fun stop(context: Context) {
    silenceFallback(context)
    AlarmService.stop(context)
  }

  /** Prévient le serveur. Renvoie true s'il faut encore sonner, false si l'alerte est close, null sans réponse. */
  fun receipt(context: Context, payload: Payload, event: String): Boolean? {
    val server = prefs(context).getString("server", "").orEmpty()
    if (server.isEmpty() || payload.receipt.isEmpty()) return null
    var connection: HttpURLConnection? = null
    return try {
      connection = URL("$server/api/alarms/receipt/").openConnection() as HttpURLConnection
      connection.requestMethod = "POST"
      connection.connectTimeout = 8000
      connection.readTimeout = 8000
      connection.doOutput = true
      connection.setRequestProperty("Content-Type", "application/json")
      connection.outputStream.use {
        it.write(JSONObject().put("receipt", payload.receipt).put("event", event).toString().toByteArray())
      }
      if (connection.responseCode != 200) null
      else JSONObject(connection.inputStream.bufferedReader().use { it.readText() }).getBoolean("active")
    } catch (e: Exception) {
      Log.w(TAG, "Accusé non transmis : $e")
      null
    } finally { connection?.disconnect() }
  }

  fun manager(context: Context) = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

  @Suppress("DEPRECATION")
  private fun builder(context: Context, channel: String): Notification.Builder {
    if (Build.VERSION.SDK_INT < 26) return Notification.Builder(context).setPriority(Notification.PRIORITY_MAX)
    val names = mapOf(RINGING to "Sonnerie d'alarme", FALLBACK to "Sonnerie d'alarme (secours)", ENDED to "Alertes manquées")
    manager(context).createNotificationChannel(
      NotificationChannel(channel, names[channel], if (channel == ENDED) NotificationManager.IMPORTANCE_DEFAULT else NotificationManager.IMPORTANCE_HIGH).apply {
        lockscreenVisibility = Notification.VISIBILITY_PUBLIC
        if (channel == FALLBACK) {
          setSound(Uri.parse("android.resource://${context.packageName}/${R.raw.coldchain_alarme}"), alarmAudio())
          enableVibration(true)
        } else setSound(null, null)
      }
    )
    return Notification.Builder(context, channel)
  }

  fun alarmAudio(): AudioAttributes = AudioAttributes.Builder()
    .setUsage(AudioAttributes.USAGE_ALARM).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()

  /** Notification d'alarme : ouvre l'écran d'alarme par-dessus l'écran verrouillé. */
  fun notification(context: Context, payload: Payload, channel: String = RINGING): Notification {
    val immutable = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
    val screen = PendingIntent.getActivity(context, 1, payload.into(Intent(context, AlarmActivity::class.java)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), immutable)
    val silence = PendingIntent.getService(context, 2, Intent(context, AlarmService::class.java).setAction(AlarmService.SILENCE), immutable)
    return builder(context, channel).setSmallIcon(android.R.drawable.ic_dialog_alert)
      .setContentTitle(payload.heading).setContentText(payload.text).setStyle(Notification.BigTextStyle().bigText(payload.text))
      .setCategory(Notification.CATEGORY_ALARM).setVisibility(Notification.VISIBILITY_PUBLIC).setColor(0xFFB62E37.toInt())
      .setOngoing(true).setContentIntent(screen).setFullScreenIntent(screen, true).setDeleteIntent(silence)
      .addAction(Notification.Action.Builder(null, "Couper le son", silence).build()).build()
  }

  /** Affichée pendant la seconde où l'on vérifie qu'une alerte reçue en retard est toujours d'actualité. */
  fun checking(context: Context): Notification = builder(context, ENDED).setSmallIcon(android.R.drawable.ic_dialog_info)
    .setContentTitle("Cold Chain").setContentText("Vérification d'une alerte reçue en retard…").build()

  fun missed(context: Context, payload: Payload) {
    val open = context.packageManager.getLaunchIntentForPackage(context.packageName) ?: return
    manager(context).notify(OTHER_ID, builder(context, ENDED).setSmallIcon(android.R.drawable.ic_dialog_alert)
      .setContentTitle("Alerte sans réponse").setContentText(payload.text).setAutoCancel(true)
      .setContentIntent(PendingIntent.getActivity(context, 3, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)).build())
  }
}
