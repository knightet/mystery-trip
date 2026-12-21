package com.taetaeso.mysterytrip.data

import androidx.datastore.core.DataStore
import kotlinx.coroutines.flow.MutableStateFlow

/** A file that is only pretended. */
class MemoryStore<T>(first: T) : DataStore<T> {
    override val data = MutableStateFlow(first)
    override suspend fun updateData(transform: suspend (t: T) -> T): T = transform(data.value).also { data.value = it }
}
