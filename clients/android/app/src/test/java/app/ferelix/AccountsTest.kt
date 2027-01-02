package app.ferelix

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class AccountsTest {
    @Test
    fun onlyAColdStartPlaysTheLogo() {
        assertEquals(true, coldLaunch(true, false))
        assertEquals(false, coldLaunch(true, true))
        assertEquals(false, coldLaunch(false, false))
    }

    @Test
    fun customOrderKeepsNewAccountsLastAndSkipsRemovedOnes() {
        val added = listOf("a", "b", "c", "d")
        assertEquals(added, orderedAccounts(added, null) { it })
        assertEquals(listOf("c", "b", "a", "d"), orderedAccounts(added, "c,gone,b,a") { it })
    }

    @Test
    fun replacingKeepsPositionAndReaddingGoesLast() {
        val ids = listOf(9, 4, 8, 1, 3)
        val positions = listOf(0, 1, 2, 3, 4)
        assertEquals(2, accountPosition(ids, positions, 8))
        assertEquals(5, accountPosition(ids.drop(1), positions.drop(1), 9))
        org.junit.Assert.assertThrows(IllegalStateException::class.java) {
            accountPosition(ids, positions, 7)
        }
    }

    @Test
    fun startupRequiresAValidChoiceOnlyWhenSharing() {
        assertNull(startupAccount(emptyList(), "a", true))
        assertEquals("a", startupAccount(listOf("a"), null, false))
        val users = listOf("a", "b")
        assertNull(startupAccount(users, "b", false))
        assertEquals("b", startupAccount(users, "b", true))
        assertNull(startupAccount(users, "removed", true))
    }
}
