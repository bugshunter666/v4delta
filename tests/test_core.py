import unittest

from v4delta.core import SimulationError, Simulator

ETH = "0x0000000000000000000000000000000000000000"
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"


class ScopeTests(unittest.TestCase):
    def test_operation_outside_unlock_is_rejected(self):
        sim = Simulator()
        with self.assertRaises(SimulationError) as ctx:
            sim.swap(ETH, 100, USDC, 90)
        self.assertIn("ManagerLocked", str(ctx.exception))

    def test_nested_unlock_is_rejected(self):
        sim = Simulator()
        sim.unlock()
        with self.assertRaises(SimulationError) as ctx:
            sim.unlock()
        self.assertIn("AlreadyUnlocked", str(ctx.exception))

    def test_lock_without_unlock_is_rejected(self):
        with self.assertRaises(SimulationError):
            Simulator().lock()


class SwapTests(unittest.TestCase):
    def test_unsettled_swap_reverts_at_lock(self):
        sim = Simulator()
        sim.unlock()
        sim.swap(ETH, 100, USDC, 90)
        verdict = sim.lock()
        self.assertFalse(verdict["settled"])
        self.assertEqual(verdict["revert"], "CurrencyNotSettled")
        self.assertEqual(verdict["unsettled"], {ETH: -100, USDC: 90})

    def test_fully_settled_swap_passes(self):
        sim = Simulator()
        sim.unlock()
        sim.swap(ETH, 100, USDC, 90)
        sim.settle(ETH, 100)
        sim.take(USDC, 90)
        verdict = sim.lock()
        self.assertTrue(verdict["settled"])
        self.assertIsNone(verdict["revert"])

    def test_settling_only_one_side_still_reverts_and_names_the_other(self):
        sim = Simulator()
        sim.unlock()
        sim.swap(ETH, 100, USDC, 90)
        sim.settle(ETH, 100)
        verdict = sim.lock()
        self.assertEqual(verdict["unsettled"], {USDC: 90})

    def test_over_settle_flips_the_delta_positive(self):
        sim = Simulator()
        sim.unlock()
        sim.swap(ETH, 100, USDC, 90)
        sim.settle(ETH, 120)   # paid 20 too much
        verdict = sim.lock()
        self.assertEqual(verdict["unsettled"][ETH], 20)


class ResolverTests(unittest.TestCase):
    def test_take_can_borrow_creating_a_negative_delta(self):
        sim = Simulator()
        sim.unlock()
        sim.take(ETH, 50)
        self.assertEqual(sim.outstanding(), {ETH: -50})
        sim.settle(ETH, 50)
        self.assertTrue(sim.lock()["settled"])

    def test_mint_then_burn_round_trips(self):
        sim = Simulator()
        sim.unlock()
        sim.mint(ETH, 30)
        sim.settle(ETH, 30)
        sim.burn(ETH, 30)
        self.assertEqual(sim.outstanding(), {ETH: 30})
        sim.take(ETH, 30)
        self.assertTrue(sim.lock()["settled"])

    def test_clear_forfeits_a_positive_delta(self):
        sim = Simulator()
        sim.unlock()
        sim.burn(ETH, 7)
        sim.clear(ETH)
        self.assertTrue(sim.lock()["settled"])

    def test_clear_requires_a_positive_delta(self):
        sim = Simulator()
        sim.unlock()
        sim.swap(ETH, 10, USDC, 9)
        with self.assertRaises(SimulationError) as ctx:
            sim.clear(ETH)
        self.assertIn("positive delta", str(ctx.exception))

    def test_donate_cannot_credit_the_caller(self):
        sim = Simulator()
        sim.unlock()
        with self.assertRaises(SimulationError):
            sim.donate(ETH, 5, USDC, 0)


class ExplainTests(unittest.TestCase):
    def test_explain_names_who_owes_what(self):
        sim = Simulator()
        sim.unlock()
        sim.swap(ETH, 100, USDC, 90)
        lines = sim.explain()
        self.assertTrue(any("must settle 100" in line for line in lines))
        self.assertTrue(any("must take 90" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
