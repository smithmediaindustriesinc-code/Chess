package com.chessgame.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.material3.ButtonDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// The same colors as the Chess App.
private val LIGHT = lightColorScheme(
    background = Color(0xFFE9EBEE), onBackground = Color(0xFF1C1E21),
    surface = Color(0xFFFFFFFF), onSurface = Color(0xFF1C1E21),
    surfaceContainer = Color(0xFFFFFFFF), surfaceContainerHigh = Color(0xFFFFFFFF),
    surfaceContainerHighest = Color(0xFFECF0F5),
    onSurfaceVariant = Color(0xFF5F6368), outline = Color(0xFFBEC2C8),
    primary = Color(0xFF2E6F40), onPrimary = Color.White, error = Color(0xFFB42828),
)
private val DARK = darkColorScheme(
    background = Color(0xFF202124), onBackground = Color(0xFFE8EAED),
    surface = Color(0xFF2D2F33), onSurface = Color(0xFFE8EAED),
    surfaceContainer = Color(0xFF2D2F33), surfaceContainerHigh = Color(0xFF2D2F33),
    surfaceContainerHighest = Color(0xFF3A3D42),
    onSurfaceVariant = Color(0xFFA4A9B0), outline = Color(0xFF54585E),
    primary = Color(0xFF6FBF85), onPrimary = Color(0xFF10301A), error = Color(0xFFF2786E),
)

@Composable
fun ChessTheme(dark: Boolean, content: @Composable BoxScope.() -> Unit) {
    MaterialTheme(colorScheme = if (dark) DARK else LIGHT) {
        CompositionLocalProvider(LocalContentColor provides MaterialTheme.colorScheme.onBackground) {
            Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).safeDrawingPadding(), content = content)
        }
    }
}

/** The app's one kind of button. `strong` is for the main thing to do, or a switch that is on. */
@Composable
fun ChessButton(
    label: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    strong: Boolean = false,
) {
    val shape = RoundedCornerShape(8.dp)
    val padding = PaddingValues(horizontal = 6.dp, vertical = 4.dp)
    val text = @Composable {
        Text(label, fontSize = 15.sp, lineHeight = 17.sp, textAlign = TextAlign.Center, maxLines = 2,
            overflow = TextOverflow.Ellipsis, fontWeight = if (strong) FontWeight.Bold else FontWeight.Normal)
    }
    val sized = modifier.heightIn(min = 48.dp)
    if (strong) Button(onClick, sized, enabled, shape, contentPadding = padding) { text() }
    else OutlinedButton(
        onClick, sized, enabled, shape, contentPadding = padding,
        colors = ButtonDefaults.outlinedButtonColors(
            containerColor = MaterialTheme.colorScheme.surface, contentColor = MaterialTheme.colorScheme.onSurface,
        ),
    ) { text() }
}
