package surco.core

import kotlin.random.Random
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** Lo que se puede escoger desde el coche, con el dedo o con la voz. */
class RackTest {
    private var n = 0
    private fun song(artist: String, album: String, title: String, genre: String = "Rock", band: String? = null, year: String? = null) =
        (++n).let { Song("/m/${band ?: artist}/$album/$it.flac", 1, 1, it.toLong(), title, artist, band, album, genre, year, it, 1, 60.0, "FLAC", 44100, 16, 2, 0, 0, null, Loudness(null, null, null, null)) }

    private val shelf = Shelf(assemble(listOf(
        song("Los Faros", "Marea alta", "Uno"), song("Los Faros", "Marea alta", "Dos"), song("Los Faros", "Marea alta", "Tres"),
        song("Los Faros", "Faro largo", "Norte", year = "1999"), song("Los Faros", "Faro largo", "Sur", year = "1999"),
        song("Ñandú", "Canción de cuna", "Arrullo", "Folk"),
        song("Los Faros", "Mezcla", "Uno más", "Pop", "Varios artistas"), song("Björk", "Mezcla", "Otra", "Pop", "Varios artistas"),
    ), listOf("/m")))
    private fun track(title: String) = shelf.tracks.values.first { it.title == title }
    private fun disc(title: String) = shelf.discs.first { it.title == title }
    private val lists = listOf(
        Playlist(5, "Ruta del sur", 1.0, listOf("Dos", "Otra", "Norte").map { track(it).pk }.let { listOf(it[0], "de otra|parte|nada", it[1], it[2]) }, false),
        Playlist(-9, "Vacía", 2.0, listOf("x|y|z"), false),
    )
    private val rack = Rack({ shelf }, { lists }, Random(1))

    private fun titles(id: String) = rack.rows(id)!!.map { it.title }
    private fun songs(o: Order?) = o!!.ids.map { shelf.tracks[it]!!.title }
    private fun row(id: String, title: String) = rack.rows(id)!!.first { it.title == title }

    @Test fun theTabs() {
        val tabs = rack.rows(Rack.ROOT)!!
        assertEquals(listOf("Listas", "Discos", "Artistas", "Géneros"), tabs.map { it.title }) // Android Auto no enseña más de cuatro
        assertTrue(tabs.all { it.opens && !it.plays && rack.rows(it.id) != null })
    }

    @Test fun withoutMusicItSaysWhatToDo() {
        val empty = Rack({ Shelf(emptyList()) }, { emptyList() })
        val only = empty.rows(Rack.ROOT)!!.single()
        assertEquals("No hay música" to true, only.title to only.opens) // el coche no enseña lo que no se abre
        assertEquals(listOf("Abre Surco en tu teléfono para buscarla"), empty.rows(only.id)!!.map { it.title })
        assertNull(empty.speak(Wish()))
    }

    @Test fun lists() {
        val rows = rack.rows("listas")!!
        assertEquals(listOf("Todo en aleatorio", "Ruta del sur"), rows.map { it.title }) // la que aquí no tiene nada que tocar no sale
        assertEquals(listOf("8 canciones", "3 canciones"), rows.map { it.sub })
        assertTrue(rows[0].plays && !rows[0].opens && rows[1].opens)
        val all = rack.order(rows[0].id)!!
        assertEquals(shelf.tracks.keys, all.ids.toSet())
        assertNotEquals(shelf.tracks.keys.toList(), all.ids)
        assertEquals("{}", all.ctx.toString())
    }

    @Test fun insideAList() {
        val id = rack.rows("listas")!![1].id
        assertEquals(listOf("Aleatorio", "Dos", "Otra", "Norte"), titles(id))
        assertEquals("Björk", row(id, "Otra").sub)
        val o = rack.order(row(id, "Otra").id)!!
        assertEquals(listOf("Dos", "Otra", "Norte") to 1, songs(o) to o.i)
        assertEquals("""{"list":5}""", o.ctx.toString()) // lo mismo que manda la página
        val mixed = rack.order(row(id, "Aleatorio").id)!!
        assertEquals(setOf("Dos", "Otra", "Norte") to 0, songs(mixed).toSet() to mixed.i)
        assertEquals("""{"list":5}""", mixed.ctx.toString())
    }

    @Test fun discs() {
        assertEquals(listOf("Canción de cuna", "Faro largo", "Marea alta", "Mezcla"), titles("discos"))
        val row = row("discos", "Marea alta")
        assertEquals("Los Faros", row.sub)
        assertEquals(disc("Marea alta"), row.cover)
        assertEquals(listOf("Uno", "Dos", "Tres"), titles(row.id))
        val o = rack.order(row(row.id, "Tres").id)!!
        assertEquals(listOf("Uno", "Dos", "Tres") to 2, songs(o) to o.i)
        assertEquals("""{"album":"${disc("Marea alta").id}"}""", o.ctx.toString())
        assertEquals("Björk", row(row("discos", "Mezcla").id, "Otra").sub) // en un disco de varios sí hace falta decir de quién es
        assertEquals("", row(row.id, "Uno").sub)
    }

    /** Un lomo de la pantalla de inicio: se toca y suena completo. */
    @Test fun wholeDiscsAndLists() {
        val faro = disc("Faro largo")
        val o = rack.order("disco:${faro.id}")!!
        assertEquals(listOf("Norte", "Sur") to 0, songs(o) to o.i)
        assertEquals("""{"album":"${faro.id}"}""", o.ctx.toString())
        val list = rack.order("lista:5")!!
        assertEquals(listOf("Dos", "Otra", "Norte") to """{"list":5}""", songs(list) to list.ctx.toString())
        assertEquals(Spine("disco:${faro.id}", "Faro largo", "Los Faros", listOf(faro), 2), rack.spine("disco:${faro.id}"))
        assertEquals(Spine("lista:5", "Ruta del sur", "", listOf(disc("Marea alta"), disc("Mezcla"), faro), 3), rack.spine("lista:5"))
        for (id in listOf("disco:nada", "lista:77", "lista:-9", "artista:los faros", "~:todo", "")) assertNull(rack.spine(id), id)
    }

    @Test fun artists() {
        assertEquals(listOf("Björk", "Los Faros", "Ñandú", "Varios artistas"), titles("artistas"))
        val faros = row("artistas", "Los Faros")
        assertEquals("6 canciones", faros.sub)
        assertEquals(listOf("Aleatorio", "Faro largo", "Marea alta", "Uno más"), titles(faros.id)) // sus discos por año, y lo que tiene en los de varios
        assertEquals(setOf("Uno", "Dos", "Tres", "Norte", "Sur", "Uno más"), songs(rack.order(row(faros.id, "Aleatorio").id)).toSet())
        val o = rack.order(row(faros.id, "Uno más").id)!!
        assertEquals("Uno más", songs(o)[o.i])
        assertEquals(listOf("Aleatorio", "Arrullo"), titles(row("artistas", "Ñandú").id)) // con un solo disco no hay que escoger
    }

    @Test fun genres() {
        assertEquals(listOf("Folk", "Pop", "Rock"), titles("generos"))
        assertEquals(listOf("Aleatorio", "Faro largo", "Marea alta"), titles(row("generos", "Rock").id))
        assertEquals(5, rack.order(row(row("generos", "Rock").id, "Aleatorio").id)!!.ids.size)
    }

    /** Los discos se escogen mejor viendo la portada grande; las letras y las canciones, en renglones. */
    @Test fun wherePicturesHelp() {
        assertEquals(listOf(false, true, false, false), rack.rows(Rack.ROOT)!!.map { it.pictures })
        assertEquals(listOf(false, false), rack.rows("listas")!!.map { it.pictures })
        assertTrue((rack.rows("artistas")!! + rack.rows("generos")!!).all { it.pictures })
        assertTrue(rack.rows("discos")!!.none { it.pictures })
    }

    @Test fun whatIsNoLongerThere() {
        for (id in listOf("disco:nada", "lista:77", "lista:x", "artista:Nadie", "genero:Nada", "", "otra cosa", "+5:disco:nada", "+x:discos")) assertNull(rack.rows(id), id)
        val gone = row("discos", "Marea alta").id
        for (id in listOf(">nada:$gone", "~:lista:77", ">x", "~", "discos", "", "disco:nada", "lista:-9", "lista:x", "artista:los faros")) assertNull(rack.order(id), id)
        assertNull(rack.item("disco:nada"))
        assertEquals("Marea alta", rack.item(gone)!!.title)
        assertEquals("Tres", rack.item(row(gone, "Tres").id)!!.title)
        assertEquals("Discos", rack.item("discos")!!.title)
        for (id in listOf(Rack.ROOT) + rack.rows(Rack.ROOT)!!.map { it.id }) for (r in rack.rows(id)!!) assertEquals(r.title to r.sub, rack.item(r.id)!!.let { it.title to it.sub }, r.id)
    }

    /** Todo lo que se puede llegar a tocar desde un renglón. */
    private fun Rack.reach(id: String): List<Choice> = rows(id)!!.also { assertTrue(it.size <= Rack.MOST, "$id trae ${it.size}") }
        .flatMap { if (it.opens && (it.id.startsWith("+") || it.id.startsWith("discos:"))) reach(it.id) else listOf(it) }

    @Test fun aHugeLibrary() {
        val many = Shelf(assemble(('A'..'Z').flatMap { a -> (1..if (a == 'M') 450 else 20).map { song("Artista $a", "$a disco $it", "Una") } } + song("X", "El álamo", "Una") + song("X", "123", "Una"), listOf("/m")))
        val r = Rack({ many }, { emptyList() })
        val rows = r.rows("discos")!!
        assertEquals(('A'..'Z').map { "$it" } + "#", rows.map { it.title })
        assertEquals("21 discos", rows[0].sub) // «El álamo» va en la A
        assertEquals(false to true, r.rows(Rack.ROOT)!![1].pictures to rows.all { it.pictures })
        assertEquals(many.discs.map { it.id }.toSet(), r.reach("discos").map { it.cover!!.id }.toSet())
        assertEquals(many.discs.size, r.reach("discos").size)
        assertEquals(Rack.LONGEST, r.order(r.rows("listas")!![0].id)!!.ids.size)
    }

    @Test fun aLongList() {
        val many = Shelf(assemble((1..450).map { song("Alguien", "Todas", "Pista $it") }, listOf("/m")))
        val list = Playlist(1, "Larga", 1.0, many.tracks.values.map { it.pk }, false)
        val r = Rack({ many }, { listOf(list) })
        val rows = r.reach("lista:1")
        assertEquals(listOf("Aleatorio") + (1..450).map { "Pista $it" }, rows.map { it.title })
        val o = r.order(rows[400].id)!!
        assertEquals(450 to 399, o.ids.size to o.i)
    }

    @Test fun searching() {
        fun find(text: String) = rack.find(text).map { "${it.group}: ${it.title}" }
        assertEquals(listOf("Artistas: Los Faros", "Discos: Faro largo"), find("FARO"))
        assertEquals(listOf("Discos: Canción de cuna"), find("cancion"))
        assertEquals(listOf("Artistas: Ñandú"), find("nandu"))
        assertEquals(listOf("Listas: Ruta del sur", "Canciones: Sur"), find("sur"))
        assertEquals(listOf("Canciones: Dos"), find("dos los faros"))
        assertEquals(emptyList(), find("  ¿? "))
        assertEquals(emptyList(), find("no existe"))
        val o = rack.order(rack.find("sur").last().id)!!
        assertEquals("Sur", songs(o)[o.i])
    }

    @Test fun byVoice() {
        fun say(text: String) = rack.speak(Wish(text))?.let { o -> if (o.i == 0 && o.ctx.length() == 0) songs(o).toSet() else songs(o)[o.i] to o.ctx.keys().asSequence().single() }
        val faros = setOf("Uno", "Dos", "Tres", "Norte", "Sur", "Uno más")
        for (text in listOf("Los Faros", "los faros", "pon a los faros", "música de Los Faros", "reproduce canciones de los faros", "algo de Los Faros", "el grupo los faros")) assertEquals(faros, say(text), text)
        for (text in listOf("faro largo", "el disco Faro Largo", "pon el álbum faro largo de los faros", "Faro largo de Los Faros")) assertEquals("Norte" to "album", say(text), text)
        for (text in listOf("dos", "la canción dos", "Dos de Los Faros", "toca la rola dos")) assertEquals("Dos" to "album", say(text), text)
        for (text in listOf("ruta del sur", "mi lista ruta del sur", "pon la playlist ruta", "lista de reproducción Ruta del Sur")) assertEquals("Dos" to "list", say(text), text)
        for (text in listOf("canción de cuna", "pon la canción de cuna")) assertEquals("Arrullo" to "album", say(text), text)
        for (text in listOf("folk", "música folk", "el género folk")) assertEquals(setOf("Arrullo"), say(text), text)
        for (text in listOf("no existe", "la canción que no existe", "el disco dos")) assertNull(say(text), text)
        assertEquals(shelf.tracks.size, (say("") as Set<*>).size) // «pon música»
        assertEquals(shelf.tracks.size, (say("música") as Set<*>).size)
    }

    @Test fun whatAndroidAlreadyUnderstood() {
        fun first(w: Wish) = rack.speak(w)?.let { songs(it)[it.i] }
        assertEquals("Dos", first(Wish("dos los faros", artist = "Los Faros", title = "Dos")))
        assertEquals("Norte", first(Wish("x", artist = "los faros", album = "faro largo")))
        assertEquals("Arrullo", first(Wish("x", genre = "FOLK")))
        assertEquals("Dos", first(Wish("x", playlist = "ruta del sur")))
        assertTrue(first(Wish("x", artist = "Los Faros")) in setOf("Uno", "Dos", "Tres", "Norte", "Sur", "Uno más"))
        assertNull(first(Wish("x", artist = "Nadie", title = "Dos"))) // otra canción que se llama igual no es la que pidieron
        assertEquals("Arrullo", first(Wish("arrullo", artist = "Nadie")))
    }
}
