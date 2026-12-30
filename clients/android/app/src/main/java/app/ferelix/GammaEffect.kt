@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import android.content.Context
import android.opengl.GLES20
import androidx.media3.common.VideoFrameProcessingException
import androidx.media3.common.util.GlProgram
import androidx.media3.common.util.GlUtil
import androidx.media3.common.util.Size
import androidx.media3.effect.BaseGlShaderProgram
import androidx.media3.effect.GlEffect

// Media3 supplies RGB textures. Preserve alpha and values above reference white
// in the high precision HDR pipeline. The UI and subtitles stay outside the shader.
internal class GammaEffect : GlEffect {
    @Volatile var exponent = 1f

    override fun toGlShaderProgram(context: Context, useHdr: Boolean): BaseGlShaderProgram =
        glCall {
            val program = GlProgram(
                """
                attribute vec2 position;
                varying vec2 uv;
                void main() {
                    gl_Position = vec4(position, 0.0, 1.0);
                    uv = position * 0.5 + 0.5;
                }
                """.trimIndent(),
                """
                precision highp float;
                uniform highp sampler2D video;
                uniform float gammaValue;
                varying vec2 uv;
                void main() {
                    vec4 pixel = texture2D(video, uv);
                    gl_FragColor = vec4(pow(max(pixel.rgb, vec3(0.0)), vec3(gammaValue)), pixel.a);
                }
                """.trimIndent(),
            )
            program.setBufferAttribute("position", floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f), 2)
            object : BaseGlShaderProgram(useHdr, 1) {
                override fun configure(inputWidth: Int, inputHeight: Int) = Size(inputWidth, inputHeight)

                override fun drawFrame(inputTexId: Int, presentationTimeUs: Long) = glCall {
                    program.use()
                    program.setSamplerTexIdUniform("video", inputTexId, 0)
                    program.setFloatUniform("gammaValue", exponent)
                    program.bindAttributesAndUniforms()
                    GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
                    GlUtil.checkGlError()
                }

                override fun release() {
                    try {
                        glCall { program.delete() }
                    } finally {
                        super.release()
                    }
                }
            }
        }

    private inline fun <T> glCall(block: () -> T): T =
        try {
            block()
        } catch (e: GlUtil.GlException) {
            throw VideoFrameProcessingException.from(e)
        }
}
