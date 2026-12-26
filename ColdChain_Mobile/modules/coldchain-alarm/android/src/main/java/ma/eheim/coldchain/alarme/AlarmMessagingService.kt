package ma.eheim.coldchain.alarme

import com.google.firebase.messaging.RemoteMessage
import expo.modules.notifications.service.ExpoFirebaseMessagingService

/** Réveillé par Android à chaque message push, même application fermée. Les autres messages suivent le chemin d'Expo. */
class AlarmMessagingService : ExpoFirebaseMessagingService() {
  override fun onMessageReceived(remoteMessage: RemoteMessage) {
    val late = System.currentTimeMillis() - remoteMessage.sentTime > 2 * 60_000
    val payload = Payload.from(remoteMessage.data, late)
    if (payload == null) super.onMessageReceived(remoteMessage) else Alarm.trigger(applicationContext, payload)
  }
}
