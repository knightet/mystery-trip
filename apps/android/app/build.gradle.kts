import java.io.StringReader
import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

// Keys and addresses live in local.properties only; local.properties.example lists the names.
val localProperties = Properties().apply {
    providers.fileContents(rootProject.layout.projectDirectory.file("local.properties"))
        .asText.orNull?.let { load(StringReader(it)) }
}

fun local(name: String, default: String = ""): String = localProperties.getProperty(name) ?: default
fun quoted(value: String): String = "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

android {
    namespace = "com.taetaeso.mysterytrip"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.taetaeso.mysterytrip"
        minSdk = 26 // java.time without desugaring; above what the Kakao Maps SDK needs
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"

        // The Kakao map comes for ARM only. With libraries for other processors in the app, an emulator picks
        // those and has no map. With ARM alone it translates.
        //noinspection ChromeOsAbiSupport
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }

        buildConfigField("String", "KAKAO_NATIVE_APP_KEY", quoted(local("KAKAO_NATIVE_APP_KEY")))
        buildConfigField("String", "API_BASE_URL", quoted(local("API_BASE_URL")))
    }

    // Without a key of its own the release build still works, but the APK cannot be installed.
    val releaseKey = local("RELEASE_STORE_FILE").takeIf(String::isNotBlank)?.let { path ->
        signingConfigs.create("release") {
            storeFile = file(path)
            storePassword = local("RELEASE_STORE_PASSWORD")
            keyAlias = local("RELEASE_KEY_ALIAS", "mysterytrip")
            keyPassword = local("RELEASE_STORE_PASSWORD")
        }
    }

    buildTypes {
        debug {
            buildConfigField("boolean", "USE_FAKE_API", local("USE_FAKE_API", "true").toBoolean().toString())
        }
        release {
            // The examples are not packed into a release, so it always talks to the server.
            buildConfigField("boolean", "USE_FAKE_API", "false")
            signingConfig = releaseKey
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    testOptions {
        unitTests.all {
            it.inputs.dir(contractsDir).withPathSensitivity(PathSensitivity.RELATIVE)
            // RideNamesTest checks that its terminals have English names.
            it.inputs.file(contractsDir.file("../../db/seed/transit_timetable.json")).withPathSensitivity(PathSensitivity.RELATIVE)
            it.systemProperty("contracts.dir", contractsDir.asFile.path)
        }
    }
}

val contractsDir: Directory
    get() = rootProject.layout.projectDirectory.dir("../../packages/contracts")

/** Copies JSON files the team owns into the assets, so the app never keeps a copy of its own. */
abstract class CopyContractJson : DefaultTask() {
    @get:InputDirectory
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val from: DirectoryProperty

    @get:Input
    abstract val folder: Property<String>

    @get:OutputDirectory
    abstract val assets: DirectoryProperty

    @get:Inject
    abstract val files: FileSystemOperations

    @TaskAction
    fun copy() {
        files.sync {
            from(this@CopyContractJson.from) { include("*.json") }
            into(assets.dir(folder.map { "contracts/$it" }))
        }
    }
}

/** An APK to hand in that has no server to talk to is of no use, so it is better not made. */
abstract class CheckServerAddress : DefaultTask() {
    @get:Input
    abstract val address: Property<String>

    @TaskAction
    fun check() {
        if (!address.get().startsWith("https://")) {
            throw GradleException("A release needs API_BASE_URL=https://.../api/v1/ in local.properties. See docs/android_build.md.")
        }
    }
}

val checkServerAddress = tasks.register<CheckServerAddress>("checkServerAddress") { address = local("API_BASE_URL") }
tasks.matching { it.name == "packageRelease" }.configureEach { dependsOn(checkServerAddress) }

androidComponents {
    onVariants { variant ->
        val folders = if (variant.debuggable) listOf("config", "examples") else listOf("config")
        folders.forEach { name ->
            val suffix = variant.name.replaceFirstChar(Char::uppercase) + name.replaceFirstChar(Char::uppercase)
            val copy = tasks.register<CopyContractJson>("copyContract$suffix") {
                from = contractsDir.dir(name)
                folder = name
            }
            variant.sources.assets?.addGeneratedSourceDirectory(copy, CopyContractJson::assets)
        }
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.navigation.compose)
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.ui.tooling.preview)
    implementation(libs.compose.material3)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.androidx.datastore)
    implementation(libs.retrofit)
    implementation(libs.retrofit.serialization)
    implementation(libs.kakao.maps)

    debugImplementation(libs.compose.ui.tooling)

    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
    testImplementation(libs.okhttp.mockwebserver)
}
