package surco.app

import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import surco.core.Row
import surco.core.Sql

/** El SQLite de Android, como lo pide el núcleo. */
class PhoneSql(context: Context) : SQLiteOpenHelper(context, "surco.db", null, 1), Sql {
    init {
        setWriteAheadLoggingEnabled(true) // leer mientras se escanea
    }

    override fun onCreate(db: SQLiteDatabase) = Unit // las tablas las crea Store
    override fun onUpgrade(db: SQLiteDatabase, old: Int, new: Int) = Unit

    override fun run(sql: String, vararg args: Any?) = writableDatabase.execSQL(sql, args)

    override fun insert(sql: String, vararg args: Any?): Long = writableDatabase.compileStatement(sql).use { s ->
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

    override fun <T> query(sql: String, vararg args: Any?, row: (Row) -> T): List<T> =
        readableDatabase.rawQuery(sql, Array(args.size) { args[it].toString() }).use { c ->
            val r = CursorRow(c)
            ArrayList<T>(c.count).apply { while (c.moveToNext()) add(row(r)) }
        }

    override fun <T> atomic(body: () -> T): T = writableDatabase.run {
        beginTransactionNonExclusive()
        try {
            body().also { setTransactionSuccessful() }
        } finally {
            endTransaction()
        }
    }

    private class CursorRow(private val c: Cursor) : Row {
        override fun text(i: Int): String? = c.getString(i)
        override fun long(i: Int) = c.getLong(i)
        override fun real(i: Int) = c.getDouble(i)
    }
}
