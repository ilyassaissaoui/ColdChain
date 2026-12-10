import { registerRootComponent } from "expo";
import App from "./App";
import { Notifications, isExpoGo } from "./src/notifications";

// Tâche de fond (réception confirmée au serveur) : seulement dans l'application construite, pas dans Expo Go.
if (!isExpoGo) {
  const TaskManager = require("expo-task-manager");
  const { reportRing } = require("./src/background");
  const TASK = "COLDCHAIN-NOTIFICATION-TASK";
  // La tâche doit être définie au niveau du module, avant le rendu (exigence d'expo-task-manager).
  TaskManager.defineTask(TASK, async ({ data, error }) => {
    if (!error) await reportRing(data);
  });
  Notifications.registerTaskAsync(TASK).catch(() => {});
}

registerRootComponent(App);
