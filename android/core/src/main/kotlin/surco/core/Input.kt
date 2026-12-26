package surco.core

import java.io.Closeable
import java.io.IOException
import java.io.RandomAccessFile

/** Bytes que se leen por posición. Cerca del final entrega menos de los que se pidieron. */
abstract class Input(val size: Long) {
    private var start = 0L
    private var block = ByteArray(0)

    protected abstract fun fetch(at: Long, n: Int): ByteArray

    /** Las lecturas chicas salen de un bloque ya leído: un archivo cuesta una o dos idas al disco. */
    fun read(at: Long, n: Long): ByteArray {
        val len = minOf(n, size - at)
        if (at < 0 || len <= 0) return ByteArray(0)
        if (len > LARGEST) throw IOException("Una etiqueta no mide $len bytes")
        if (at < start || at + len > start + block.size) {
            if (len >= BLOCK) return fetch(at, len.toInt())
            block = fetch(at, minOf(BLOCK, size - at).toInt())
            start = at
        }
        val from = (at - start).toInt()
        return block.copyOfRange(from, minOf(from + len.toInt(), block.size))
    }

    fun read(at: Long, n: Int) = read(at, n.toLong())

    private companion object {
        const val BLOCK = 32L shl 10
        const val LARGEST = 32L shl 20
    }
}

class BytesInput(private val b: ByteArray) : Input(b.size.toLong()) {
    override fun fetch(at: Long, n: Int) = b.copyOfRange(at.toInt(), at.toInt() + n)
}

class FileInput(private val f: RandomAccessFile) : Input(f.length()), Closeable by f {
    override fun fetch(at: Long, n: Int): ByteArray {
        val b = ByteArray(n)
        var got = 0
        f.seek(at)
        while (got < n) {
            val k = f.read(b, got, n - got)
            if (k < 0) return b.copyOf(got)
            got += k
        }
        return b
    }
}
