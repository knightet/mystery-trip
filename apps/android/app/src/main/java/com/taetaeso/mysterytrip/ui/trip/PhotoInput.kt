package com.taetaeso.mysterytrip.ui.trip

import android.content.ActivityNotFoundException
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.net.Uri
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.activity.result.contract.ActivityResultContracts.TakePicture
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import androidx.core.graphics.scale
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.parts.SideButton
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException

/** Takes a picture with the camera app or picks one. Neither needs a permission. */
@Composable
fun PhotoInput(enabled: Boolean, onPhoto: (read: suspend () -> ByteArray?) -> Unit) {
    // The application, because the picture is read after this screen may have been rebuilt.
    val context = LocalContext.current.applicationContext
    val file = remember { File(context.cacheDir, "mission/photo.jpg") }
    var hasCamera by remember { mutableStateOf(true) }

    val camera = rememberLauncherForActivityResult(TakePicture()) { taken ->
        if (taken) {
            onPhoto {
                try {
                    readJpeg(context, Uri.fromFile(file))
                } finally {
                    file.delete()
                }
            }
        }
    }
    val album = rememberLauncherForActivityResult(PickVisualMedia()) { picked ->
        if (picked != null) onPhoto { readJpeg(context, picked) }
    }

    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        SideButton(
            stringResource(R.string.photo_take),
            {
                file.parentFile?.mkdirs()
                try {
                    camera.launch(FileProvider.getUriForFile(context, "${context.packageName}.photos", file))
                } catch (_: ActivityNotFoundException) {
                    hasCamera = false
                }
            },
            Modifier.weight(1f),
            enabled = enabled && hasCamera,
            icon = R.drawable.ic_camera,
        )
        SideButton(
            stringResource(R.string.photo_pick),
            { album.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly)) },
            Modifier.weight(1f),
            enabled = enabled,
            icon = R.drawable.ic_album,
        )
    }
}

private const val LONGEST_SIDE = 1600
private const val QUALITY = 85

/**
 * The picture made small enough for the server (5 MB). Writing it anew also drops everything a camera
 * hides in a picture, such as where it was taken.
 */
private suspend fun readJpeg(context: Context, uri: Uri): ByteArray? = withContext(Dispatchers.IO) {
    val picture = try {
        decode(context, uri)
    } catch (_: IOException) {
        null
    } ?: return@withContext null
    ByteArrayOutputStream().use { out ->
        picture.compress(Bitmap.CompressFormat.JPEG, QUALITY, out)
        out.toByteArray()
    }
}

private fun decode(context: Context, uri: Uri): Bitmap? {
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
        return ImageDecoder.decodeBitmap(ImageDecoder.createSource(context.contentResolver, uri)) { decoder, info, _ ->
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
            val shrink = shrink(info.size.width, info.size.height)
            decoder.setTargetSize((info.size.width * shrink).toInt(), (info.size.height * shrink).toInt())
        }
    }
    // Android 8 only. The picture may lie on its side there.
    val whole = context.contentResolver.openInputStream(uri)?.use(BitmapFactory::decodeStream) ?: return null
    val shrink = shrink(whole.width, whole.height)
    return whole.scale((whole.width * shrink).toInt(), (whole.height * shrink).toInt())
}

private fun shrink(width: Int, height: Int): Float = minOf(1f, LONGEST_SIDE.toFloat() / maxOf(width, height))
