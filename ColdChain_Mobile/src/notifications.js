// Expo Go (Android) ne gère plus les notifications push : on ne charge alors pas du tout expo-notifications.
// L'alarme fonctionne quand même, tant que l'application est ouverte (sonnerie en boucle + vibration).
import Constants from "expo-constants";

export const isExpoGo = Constants.executionEnvironment === "storeClient";
export const Notifications = isExpoGo ? null : require("expo-notifications");
