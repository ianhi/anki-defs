package com.ianhuntisaak.defs

import android.app.ForegroundServiceStartNotAllowedException
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.util.Log

/**
 * Keeps the process alive while the server has a stream job; the job itself belongs to the server.
 *
 * The service always reaches `startForeground` before it stops: Android kills an app whose
 * `startForegroundService` is followed by a stop before that call, and a stream can end within
 * milliseconds. So [stop] never stops a service that has not gone foreground yet; such a service
 * finds the jobs already done in [onStartCommand] and stops itself there.
 */
class ActiveWorkService : Service() {
    private var lastStartId = 0

    override fun onCreate() {
        super.onCreate()
        val channel = NotificationChannel(CHANNEL_ID, "Background work", NotificationManager.IMPORTANCE_LOW)
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val notification = Notification.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.stat_notify_sync)
            .setContentTitle("Defs is working…")
            .setContentText("A task is still running.")
            .setContentIntent(openAppIntent())
            .setCategory(Notification.CATEGORY_SERVICE)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .build()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        lastStartId = startId
        foreground = this
        if (!(application as DefsApp).hasActiveJobs()) stopSelf(startId)
        return START_NOT_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onTimeout(startId: Int, foregroundServiceType: Int) {
        // Stopping this keep-alive does not cancel the server's stream or any paid call in it.
        stopSelf(startId)
    }

    override fun onDestroy() {
        if (foreground === this) foreground = null
        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }

    private fun openAppIntent(): PendingIntent {
        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
        }
        return PendingIntent.getActivity(this, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }

    companion object {
        private const val CHANNEL_ID = "active-work"
        private const val NOTIFICATION_ID = 1

        /** The instance that has called `startForeground`; touched on the main thread only. */
        private var foreground: ActiveWorkService? = null

        fun start(context: Context) {
            val intent = Intent(context, ActiveWorkService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                try {
                    context.startForegroundService(intent)
                } catch (e: ForegroundServiceStartNotAllowedException) {
                    Log.w(DefsApp.TAG, "Android refused to start the work service; the job will continue", e)
                }
            } else {
                context.startForegroundService(intent)
            }
        }

        /**
         * Stops the service if it is already foreground. `stopSelf(lastStartId)` keeps it when a
         * newer start is still on its way (a job began again); that start re-checks the jobs.
         */
        fun stop() {
            Handler(Looper.getMainLooper()).post {
                foreground?.let { it.stopSelf(it.lastStartId) }
            }
        }
    }
}
