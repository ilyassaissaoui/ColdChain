import Constants from "expo-constants";
import * as Device from "expo-device";
import { Notifications, isExpoGo } from "./notifications";
import { Platform } from "react-native";
import { silencedUntil } from "./silence";

export const ALARM_CHANNEL = "coldchain-alarm";
export const CHAT_CHANNEL = "coldchain-chat";

// Une fois créé, un canal Android garde son importance et son son : pour les changer, désinstaller l'application.
export async function setupChannels() {
  if (!Notifications || Platform.OS !== "android") return;
  await Notifications.setNotificationChannelAsync(ALARM_CHANNEL, {
    name: "Alarme Cold Chain",
    description: "Incidents de température et d'humidité du réfrigérateur",
    importance: Notifications.AndroidImportance.MAX,
    sound: "alarme.wav",
    vibrationPattern: [0, 800, 400, 800, 400, 800],
    enableVibrate: true,
    enableLights: true,
    lightColor: "#FF0000",
    bypassDnd: true,   // n'a d'effet que si l'utilisateur l'autorise (voir l'onglet « Vérifier »)
    lockscreenVisibility: Notifications.AndroidNotificationVisibility.PUBLIC,
    // Flux « alarme » : suit le volume de l'alarme et reste audible avec « Ne pas déranger » en mode prioritaire.
    audioAttributes: {
      usage: Notifications.AndroidAudioUsage.ALARM,
      contentType: Notifications.AndroidAudioContentType.SONIFICATION,
    },
  });
  await Notifications.setNotificationChannelAsync(CHAT_CHANNEL, {
    name: "Conversation de l'équipe",
    importance: Notifications.AndroidImportance.HIGH,
  });
}

export function installForegroundHandler() {
  if (!Notifications) return;
  Notifications.setNotificationHandler({
    handleNotification: async ({ request }) => {
      const data = request.content.data;
      const silenced = data?.kind === "alarm" && await silencedUntil(data.incident_id) > 0;
      return { shouldShowBanner: true, shouldShowList: true, shouldPlaySound: !silenced, shouldSetBadge: false };
    },
  });
}

export async function getPushToken() {
  if (isExpoGo) throw new Error("Expo Go : pas de notification push. L'alarme sonne tant que l'application est ouverte.");
  if (!Device.isDevice) throw new Error("Un vrai téléphone est nécessaire (les notifications push ne marchent pas sur ce simulateur).");
  await setupChannels();   // doit précéder la demande de permission sur Android 13+
  let permission = await Notifications.getPermissionsAsync();
  if (!permission.granted) permission = await Notifications.requestPermissionsAsync();
  if (!permission.granted) throw new Error("Notifications refusées : les autoriser dans les réglages du téléphone.");
  const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
  if (!projectId) throw new Error("Identifiant de projet Expo manquant : lancer « eas init » (voir GUIDE).");
  return (await Notifications.getExpoPushTokenAsync({ projectId })).data;
}

// État réel des réglages qui décident si l'alarme sonne : affiché dans l'onglet « Vérifier ».
export async function phoneReport() {
  if (!Notifications) return { expoGo: true };
  const permission = await Notifications.getPermissionsAsync();
  const channel = Platform.OS === "android" ? await Notifications.getNotificationChannelAsync(ALARM_CHANNEL) : null;
  return {
    permission: permission.granted,
    channelExists: Platform.OS !== "android" || !!channel,
    importanceMax: Platform.OS !== "android" || channel?.importance === Notifications.AndroidImportance.MAX,
    bypassDnd: Platform.OS === "android" ? !!channel?.bypassDnd : null,
  };
}
