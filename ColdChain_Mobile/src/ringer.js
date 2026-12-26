// Sonnerie native Android (modules/coldchain-alarm) : sonne application fermée et écran verrouillé.
// Absente dans Expo Go et sur iPhone : l'application sonne alors elle-même, tant qu'elle est ouverte.
import { requireOptionalNativeModule } from "expo";

export const Ringer = requireOptionalNativeModule("ColdchainAlarm");
