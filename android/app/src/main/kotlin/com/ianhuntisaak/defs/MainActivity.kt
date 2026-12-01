package com.ianhuntisaak.defs

import android.app.Activity
import android.os.Bundle
import android.util.Log
import com.ianhuntisaak.defs.core.BACKEND_NAME

class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Log.i(TAG, "Defs started ($BACKEND_NAME)")
    }

    private companion object {
        const val TAG = "AnkiDefs"
    }
}
