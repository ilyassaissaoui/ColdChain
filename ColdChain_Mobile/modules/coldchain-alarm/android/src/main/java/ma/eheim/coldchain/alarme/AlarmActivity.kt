package ma.eheim.coldchain.alarme

import android.app.Activity
import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

/** Écran d'alarme, affiché par-dessus l'écran verrouillé. Prendre en charge se fait dans l'application, connecté. */
class AlarmActivity : Activity() {
  override fun onCreate(state: Bundle?) {
    super.onCreate(state)
    if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
    else @Suppress("DEPRECATION") window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON)
    window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    show(intent)
  }

  override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); show(intent) }

  override fun onStart() {
    super.onStart()
    AlarmService.onStopped = { finish() }
  }

  override fun onDestroy() { AlarmService.onStopped = null; super.onDestroy() }

  private fun show(intent: Intent) {
    val payload = Payload.from(intent)
    val dp = resources.displayMetrics.density
    fun text(value: String, size: Float, bold: Boolean = false) = TextView(this).apply {
      text = value; textSize = size; setTextColor(Color.WHITE); gravity = Gravity.CENTER
      if (bold) setTypeface(typeface, Typeface.BOLD)
      setPadding(0, 0, 0, (20 * dp).toInt())
    }
    fun button(label: String, action: () -> Unit) = Button(this).apply {
      text = label; textSize = 18f; isAllCaps = false; minHeight = (64 * dp).toInt(); setOnClickListener { action() }
    }
    setContentView(LinearLayout(this).apply {
      orientation = LinearLayout.VERTICAL
      gravity = Gravity.CENTER
      setBackgroundColor(0xFFB62E37.toInt())
      setPadding((24 * dp).toInt(), (24 * dp).toInt(), (24 * dp).toInt(), (24 * dp).toInt())
      addView(text(payload.heading, 26f, true))
      addView(text(payload.text, 18f))
      if (!payload.test) addView(button("Ouvrir l'alerte") { open(payload) })
      addView(button("Couper le son") { Alarm.stop(this@AlarmActivity); finish() })
    })
  }

  private fun open(payload: Payload) {
    val app = applicationContext
    Thread { Alarm.receipt(app, payload, "seen") }.start()
    (getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager).let { if (Build.VERSION.SDK_INT >= 26) it.requestDismissKeyguard(this, null) }
    packageManager.getLaunchIntentForPackage(packageName)?.let { startActivity(it) }
    Alarm.stop(this)
    finish()
  }
}
