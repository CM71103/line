package ai.equal.companion.device

import ai.equal.companion.MainActivity
import ai.equal.companion.data.Api
import ai.equal.companion.data.Prefs
import android.animation.ValueAnimator
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.IBinder
import android.provider.Settings
import android.net.Uri
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebView
import android.widget.FrameLayout
import android.Manifest
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import java.net.URLEncoder
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.TextView
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlin.math.abs
import kotlin.math.hypot

/**
 * The floating head (like Messenger chat heads): a small round button that stays on top of every app.
 *  - drag it anywhere; it settles on the nearest screen edge and remembers where it was
 *  - the ring shows what Unequal is doing: grey = idle, purple = working, red + dot = waiting for your OK
 *  - tap it to bring Unequal forward (a waiting approval is shown there); drag it onto the X at the bottom to turn it off
 * It needs "Display over other apps", which only the user can grant. It polls the server, so it also works off the home screen.
 */
class BubbleService : Service() {
    private lateinit var wm: WindowManager
    private lateinit var prefs: Prefs
    private lateinit var api: Api
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var head: HeadView? = null
    private var dismiss: TextView? = null
    private var lp: WindowManager.LayoutParams? = null
    private var poller: Job? = null
    private var panel: FrameLayout? = null
    private var web: WebView? = null
    private var panelLp: WindowManager.LayoutParams? = null
    private val ui = Handler(Looper.getMainLooper())

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        instance = this
        wm = getSystemService(WINDOW_SERVICE) as WindowManager
        prefs = Prefs(this)
        api = Api(prefs)
        goForeground()
        if (!Settings.canDrawOverlays(this)) { stopSelf(); return }
        addHead()
        startPolling()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int = START_STICKY

    override fun onDestroy() {
        instance = null
        poller?.cancel()
        scope.cancel()
        collapse()
        runCatching { head?.let { wm.removeView(it) } }
        runCatching { dismiss?.let { wm.removeView(it) } }
        head = null; dismiss = null
        super.onDestroy()
    }

    // ---- the always-on notification a foreground service needs (kept small and quiet) ----------------------------
    private fun goForeground() {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Floating bubble", NotificationManager.IMPORTANCE_MIN))
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val n: Notification = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentTitle("Unequal bubble is on")
            .setContentText("Tap to open Unequal. Turn it off in You > This phone.")
            .setContentIntent(open).setOngoing(true).setPriority(NotificationCompat.PRIORITY_MIN).build()
        val mic = androidx.core.content.ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        val special = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
        val withMic = if (mic && Build.VERSION.SDK_INT >= 30) special or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE else special
        try {
            ServiceCompat.startForeground(this, NOTIFICATION_ID, n, withMic)
        } catch (e: SecurityException) {                    // started from the background: Android refuses a microphone service then
            ServiceCompat.startForeground(this, NOTIFICATION_ID, n, special)
        }
    }

    // ---- the head ------------------------------------------------------------------------------------------------
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun addHead() {
        val size = dp(58)
        val saved = getSharedPreferences("equal", MODE_PRIVATE)
        val view = HeadView(this)
        val params = WindowManager.LayoutParams(
            size, size, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = saved.getInt("bubble_x", resources.displayMetrics.widthPixels - size - dp(8))
            y = saved.getInt("bubble_y", resources.displayMetrics.heightPixels / 3)
        }
        view.setOnTouchListener(Drag(params, size))
        wm.addView(view, params)
        head = view; lp = params
        applyVisibility()
    }

    private fun showDismiss(on: Boolean) {
        if (on && dismiss == null) {
            val t = TextView(this).apply {
                text = "×"; textSize = 26f; setTextColor(Color.WHITE); gravity = Gravity.CENTER
                background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(Color.argb(230, 20, 20, 20)) }
            }
            val s = dp(64)
            val p = WindowManager.LayoutParams(
                s, s, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE, PixelFormat.TRANSLUCENT
            ).apply { gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL; y = dp(48) }
            wm.addView(t, p); dismiss = t
        } else if (!on) {
            dismiss?.let { runCatching { wm.removeView(it) } }; dismiss = null
        }
    }

    private inner class Drag(val params: WindowManager.LayoutParams, val size: Int) : View.OnTouchListener {
        var downX = 0f; var downY = 0f; var startX = 0; var startY = 0; var moved = false
        override fun onTouch(v: View, e: MotionEvent): Boolean {
            when (e.action) {
                MotionEvent.ACTION_DOWN -> { downX = e.rawX; downY = e.rawY; startX = params.x; startY = params.y; moved = false }
                MotionEvent.ACTION_MOVE -> {
                    val dx = e.rawX - downX; val dy = e.rawY - downY
                    if (!moved && hypot(dx, dy) > dp(8)) { moved = true; showDismiss(true) }
                    if (moved) {
                        params.x = (startX + dx).toInt(); params.y = (startY + dy).toInt()
                        runCatching { wm.updateViewLayout(v, params) }
                    }
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) { expand(); return true }
                    val dm = resources.displayMetrics
                    val cx = params.x + size / 2; val cy = params.y + size / 2
                    showDismiss(false)
                    if (hypot((cx - dm.widthPixels / 2).toFloat(), (cy - (dm.heightPixels - dp(80))).toFloat()) < dp(70)) {
                        prefs.bubble = false; stopSelf(); return true          // dropped on the X: turn it off
                    }
                    settle(v, params, size)
                }
            }
            return true
        }
    }

    /** Glide to the nearest left or right edge, then remember the spot. */
    private fun settle(v: View, params: WindowManager.LayoutParams, size: Int) {
        val dm = resources.displayMetrics
        val target = if (params.x + size / 2 < dm.widthPixels / 2) dp(4) else dm.widthPixels - size - dp(4)
        params.y = params.y.coerceIn(dp(24), dm.heightPixels - size - dp(96))
        ValueAnimator.ofInt(params.x, target).apply {
            duration = 180
            addUpdateListener { params.x = it.animatedValue as Int; runCatching { wm.updateViewLayout(v, params) } }
            start()
        }
        getSharedPreferences("equal", MODE_PRIVATE).edit().putInt("bubble_x", target).putInt("bubble_y", params.y).apply()
    }

    // ---- the panel: the same compact bar as The Line on the PC (hold the mic to talk, typing, live steps, answers, approvals) ----
    private inner class PanelBridge {
        @JavascriptInterface fun resize(json: String) {
            val bottom = runCatching {
                val a = JSONArray(json); var m = 0.0
                for (i in 0 until a.length()) m = maxOf(m, a.getJSONArray(i).getDouble(1))
                m
            }.getOrDefault(46.0)
            ui.post {
                val lp = panelLp ?: return@post
                val maxH = (resources.displayMetrics.heightPixels * 0.78).toInt()
                lp.height = (dp(bottom.toInt() + 10)).coerceIn(dp(58), maxH)
                panel?.let { runCatching { wm.updateViewLayout(it, lp) } }
            }
        }
        @JavascriptInterface fun collapse() { ui.post { this@BubbleService.collapse() } }
        @JavascriptInterface fun openLink(url: String) {
            if (url.startsWith("http://") || url.startsWith("https://") || url.startsWith("sms:") || url.startsWith("mailto:"))
                runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
        }
    }

    @android.annotation.SuppressLint("SetJavaScriptEnabled", "ClickableViewAccessibility")
    fun expand() {
        if (panel != null) return
        val dm = resources.displayMetrics
        val box = FrameLayout(this).apply {
            background = GradientDrawable().apply { cornerRadius = dp(16).toFloat(); setColor(Color.WHITE); setStroke(dp(1), Color.parseColor("#E0E0E4")) }
            clipToOutline = true; elevation = dp(8).toFloat()
        }
        val view = WebView(this).apply {
            setBackgroundColor(Color.WHITE)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.cacheMode = WebSettings.LOAD_NO_CACHE
            addJavascriptInterface(PanelBridge(), "UnequalBubble")
            webChromeClient = object : WebChromeClient() {
                override fun onPermissionRequest(request: PermissionRequest) {
                    val ok = androidx.core.content.ContextCompat.checkSelfPermission(this@BubbleService, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                    if (ok) request.grant(request.resources) else request.deny()
                }
            }
            val token = if (prefs.token.isNotEmpty()) "&token=" + URLEncoder.encode(prefs.token, "UTF-8") else ""
            loadUrl("${prefs.server}/overlay?device=phone&v=${System.currentTimeMillis()}$token")
        }
        box.addView(view, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        val lp = WindowManager.LayoutParams(
            dm.widthPixels - dp(16), dp(66), WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL; y = dp(40)
            softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_PAN
        }
        box.setOnTouchListener { _, e -> if (e.action == MotionEvent.ACTION_OUTSIDE) collapse(); false }   // tap elsewhere: fold it away
        wm.addView(box, lp)
        panel = box; web = view; panelLp = lp
        head?.visibility = View.GONE
    }

    fun collapse() {
        web?.let { w -> runCatching { w.stopLoading(); w.loadUrl("about:blank"); w.destroy() } }   // also releases the microphone
        panel?.let { runCatching { wm.removeView(it) } }
        panel = null; web = null; panelLp = null
        applyVisibility()
    }

    private fun openApp() {
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT))
    }

    /** Hidden while the Unequal app itself is on screen (the head is for the OTHER apps). */
    fun applyVisibility() {
        head?.visibility = if (appVisible || panel != null) View.GONE else View.VISIBLE
    }

    // ---- what it shows -------------------------------------------------------------------------------------------
    private fun startPolling() {
        poller = scope.launch {
            while (isActive) {
                val next = runCatching {
                    val pending = (api.get("/api/v1/approvals?status=pending") as? JsonArray)?.size ?: 0
                    val activity = api.get("/api/v1/session/activity") as? JsonObject
                    val working = activity?.get("active")?.jsonPrimitive?.booleanOrNull == true
                    if (pending > 0) State.NEEDS else if (working) State.WORKING else State.IDLE
                }.getOrDefault(State.OFFLINE)
                head?.set(next)
                delay(if (next == State.IDLE || next == State.OFFLINE) 3000 else 1200)
            }
        }
    }

    enum class State { IDLE, WORKING, NEEDS, OFFLINE }

    /** The round head: a white disc, the Unequal mark, a ring in the state's colour, and a dot when you are needed. */
    private class HeadView(context: Context) : View(context) {
        private var state = State.IDLE
        private var pulse = 0f
        private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE; setShadowLayer(10f, 0f, 4f, Color.argb(70, 0, 0, 0)) }
        private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
        private val logo = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL; color = Color.parseColor("#0A0A0A") }
        private val dot = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#E23744") }
        private var animator: ValueAnimator? = null

        init { setLayerType(LAYER_TYPE_SOFTWARE, null) }

        fun set(s: State) {
            if (s == state) return
            state = s
            animator?.cancel()
            if (s == State.WORKING || s == State.NEEDS) {
                animator = ValueAnimator.ofFloat(0f, 1f).apply {
                    duration = 900; repeatCount = ValueAnimator.INFINITE; repeatMode = ValueAnimator.REVERSE
                    addUpdateListener { pulse = it.animatedValue as Float; invalidate() }
                    start()
                }
            } else { pulse = 0f }
            invalidate()
        }

        override fun onDetachedFromWindow() { animator?.cancel(); super.onDetachedFromWindow() }

        override fun onDraw(c: Canvas) {
            val w = width.toFloat(); val cx = w / 2; val r = w / 2 - 9f
            c.drawCircle(cx, cx, r, fill)
            ring.strokeWidth = 4f + pulse * 3f
            ring.color = when (state) {
                State.IDLE -> Color.parseColor("#D4D4D8")
                State.OFFLINE -> Color.parseColor("#E9E9EC")
                State.WORKING -> Color.parseColor("#7464E9")
                State.NEEDS -> Color.parseColor("#E23744")
            }
            c.drawCircle(cx, cx, r - 2f, ring)
            logo.alpha = if (state == State.OFFLINE) 90 else 255
            // The app's own logo (ic_fg: three bars, two long and one short), drawn black on the white disc
            val k = (w * 0.50f) / 36f                              // the bars are 36 units wide in the 108-unit icon
            c.save(); c.translate(cx, cx); c.scale(k, k); c.translate(-54f, -54.5f)
            c.drawRect(36f, 40f, 72f, 47f, logo); c.drawRect(36f, 51f, 72f, 58f, logo); c.drawRect(36f, 62f, 60f, 69f, logo)
            c.restore()
            if (state == State.NEEDS) c.drawCircle(w - 14f, 14f, 9f + pulse * 2f, dot)
        }
    }

    companion object {
        private const val CHANNEL = "bubble"
        private const val NOTIFICATION_ID = 7421
        @Volatile var instance: BubbleService? = null
        /** True while the Unequal app is in front: the head hides itself then. */
        @Volatile var appVisible = false
            set(v) { field = v; instance?.applyVisibility() }

        val running get() = instance != null

        fun start(context: Context) {
            if (!Settings.canDrawOverlays(context)) return
            androidx.core.content.ContextCompat.startForegroundService(context, Intent(context, BubbleService::class.java))
        }

        fun stop(context: Context) { context.stopService(Intent(context, BubbleService::class.java)) }
    }
}
