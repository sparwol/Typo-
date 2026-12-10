/*
 * Copyright 2019 Google Inc. All Rights Reserved.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 * http://www.apache.org/licenses/LICENSE-2.0
 *
 *  Unless required by applicable law or agreed to in writing, software
 *  distributed under the License is distributed on an "AS IS" BASIS,
 *  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 *  See the License for the specific language governing permissions and
 *  limitations under the License.
 *
 */

package com.wolfe.typo.main

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.MediatorLiveData
import androidx.lifecycle.MutableLiveData
import com.wolfe.typo.R
import com.wolfe.typo.core.Extractor
import com.wolfe.typo.core.Scanner
import com.wolfe.typo.main.MainFragment.Companion.DESIRED_HEIGHT_CROP_PERCENT
import com.wolfe.typo.main.MainFragment.Companion.DESIRED_WIDTH_CROP_PERCENT
import com.wolfe.typo.util.ProtectedStore
import com.wolfe.typo.util.SmoothedMutableLiveData

class MainViewModel(application: Application) : AndroidViewModel(application) {

    /** Text read from the camera frame (OCR), settled before it is emitted. */
    val sourceText = SmoothedMutableLiveData<String>(SMOOTHING_DURATION)

    val imageCropPercentages = MutableLiveData<Pair<Int, Int>>()
        .apply { value = Pair(DESIRED_HEIGHT_CROP_PERCENT, DESIRED_WIDTH_CROP_PERCENT) }

    val protectedDomains = MutableLiveData(ProtectedStore.load(application))

    /** Human-readable scan result for the current text and protected list. */
    val findings = MediatorLiveData<String>()

    fun setProtected(domains: List<String>) {
        ProtectedStore.save(getApplication(), domains)
        protectedDomains.value = domains
    }

    private fun refresh() {
        findings.value = describe(sourceText.value.orEmpty(), protectedDomains.value.orEmpty())
    }

    private fun describe(text: String, protectedList: List<String>): String {
        val app = getApplication<Application>()
        if (protectedList.isEmpty()) return app.getString(R.string.add_protected_hint)
        if (text.isBlank()) return app.getString(R.string.point_camera_hint)
        val hits = Scanner.scan(text, protectedList)
        val sb = StringBuilder()
        if (Extractor.hasInvisibleCharacters(text)) sb.append(app.getString(R.string.invisible_chars_warning)).append("\n\n")
        if (hits.isEmpty()) return sb.append(app.getString(R.string.no_lookalikes)).toString()
        for (hit in hits) {
            sb.append("\u26A0 ").append(hit.report.score).append("/5  ").append(hit.candidate).append('\n')
            for (f in hit.report.findings) {
                sb.append("    \u2022 ").append(f.technique).append(" \u2192 ").append(f.imitates)
                if (f.detail.isNotEmpty()) sb.append(" (").append(f.detail).append(')')
                sb.append('\n')
            }
        }
        return sb.toString().trimEnd()
    }

    init {
        findings.addSource(sourceText) { refresh() }
        findings.addSource(protectedDomains) { refresh() }
        refresh()
    }

    companion object {
        // Amount of time (in milliseconds) to wait for detected text to settle
        private const val SMOOTHING_DURATION = 50L
    }
}
