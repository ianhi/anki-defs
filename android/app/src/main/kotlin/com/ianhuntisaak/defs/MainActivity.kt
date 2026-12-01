package com.ianhuntisaak.defs

import android.app.Activity
import android.os.Bundle
import android.util.Log

class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Log.i(TAG, "Defs started")
    }

    private companion object {
        const val TAG = "AnkiDefs"
    }
}
