package com.taetaeso.mysterytrip.data

import java.io.File

/** Reads packages/contracts itself, so the tests fail as soon as the app and the contract drift apart. */
object Contracts {
    private val root = File(checkNotNull(System.getProperty("contracts.dir")))

    fun example(name: String): String = File(root, "examples/$name.json").readText()
    fun config(name: String): String = File(root, "config/$name.json").readText()
}
