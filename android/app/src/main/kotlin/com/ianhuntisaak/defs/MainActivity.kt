package com.ianhuntisaak.defs

import android.app.Activity
import android.os.Bundle
import android.util.Log
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(this))
        }
        Python.getInstance().getModule("hello").callAttr("log_version")
        Log.i(TAG, "Python started")
    }

    private companion object {
        const val TAG = "AnkiDefs"
    }
}
