package surco.app

import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteCantOpenDatabaseException
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteDiskIOException
import android.database.sqlite.SQLiteException
import android.database.sqlite.SQLiteFullException
import android.database.sqlite.SQLiteOpenHelper
import surco.core.Row
import surco.core.Sql
import surco.core.tr

/** El SQLite de Android, como lo pide el núcleo. */
class PhoneSql(context: Context) : SQLiteOpenHelper(context, "surco.db", null, 1), Sql {
    init {
        setWriteAheadLoggingEnabled(true) // leer mientras se escanea
    }

    override fun onCreate(db: SQLiteDatabase) = Unit // las tablas las crea Store
    override fun onUpgrade(db: SQLiteDatabase, old: Int, new: Int) = Unit

    /** Con el teléfono lleno no guarda, y ni siquiera abre. Lo que contesta es para programadores. */
    private inline fun <T> plain(what: () -> T): T = try {
        what()
    } catch (e: SQLiteException) {
        throw if (e is SQLiteFullException || e is SQLiteDiskIOException || e is SQLiteCantOpenDatabaseException)
            SQLiteException(tr("El teléfono está lleno. Libera espacio y vuelve a intentarlo."), e) else e
    }

    override fun run(sql: String, vararg args: Any?) = plain { writableDatabase.execSQL(sql, args) }

    override fun insert(sql: String, vararg args: Any?): Long = plain {
        writableDatabase.compileStatement(sql).use { s ->
            args.forEachIndexed { i, x ->
                when (x) {
                    null -> s.bindNull(i + 1)
                    is Double -> s.bindDouble(i + 1, x)
                    is Number -> s.bindLong(i + 1, x.toLong())
                    else -> s.bindString(i + 1, x.toString())
                }
            }
            s.executeInsert()
        }
    }

    override fun <T> query(sql: String, vararg args: Any?, row: (Row) -> T): List<T> = plain {
        readableDatabase.rawQuery(sql, Array(args.size) { args[it].toString() }).use { c ->
            val r = CursorRow(c)
            ArrayList<T>(c.count).apply { while (c.moveToNext()) add(row(r)) }
        }
    }

    override fun <T> atomic(body: () -> T): T = plain {
        writableDatabase.run {
            beginTransactionNonExclusive()
            try {
                body().also { setTransactionSuccessful() }
            } catch (e: Exception) {
                try {
                    endTransaction()
                } catch (_: SQLiteException) { // sin espacio, SQLite ya la deshizo solo, y se queja de que se lo pidan
                }
                throw e
            }.also { endTransaction() }
        }
    }

    private class CursorRow(private val c: Cursor) : Row {
        override fun text(i: Int): String? = c.getString(i)
        override fun long(i: Int) = c.getLong(i)
        override fun real(i: Int) = c.getDouble(i)
    }
}
