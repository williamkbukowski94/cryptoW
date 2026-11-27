from decimal import Decimal as D
import unittest
from rotator.derivatives import derivatives,candles

class DerivativeTests(unittest.TestCase):
    def test_constant_price_has_zero_derivatives(self):
        v,a=derivatives([(i*300,D('100')) for i in range(8)])
        self.assertTrue(all(value==0 for _,value in v+a))

    def test_linear_price_has_correct_velocity_and_zero_acceleration(self):
        v,a=derivatives([(i*300,D(100+10*i)) for i in range(8)])
        self.assertEqual([value for _,value in v],[D(2)]*7)
        self.assertEqual([value for _,value in a],[D(0)]*6)

    def test_quadratic_price_has_constant_acceleration(self):
        v,a=derivatives([(i*300,D(100+(i*5)**2)) for i in range(8)])
        self.assertEqual(v[0],(300,D(5)))
        self.assertEqual([value for _,value in a],[D(2)]*6)

    def test_falling_price_keeps_signed_velocity(self):
        v,a=derivatives([(i*300,D(100-5*i)) for i in range(8)])
        self.assertEqual([value for _,value in v],[D(-1)]*7)
        self.assertTrue(all(value==0 for _,value in a))

    def test_gap_breaks_acceleration(self):
        v,a=derivatives([(0,100),(300,105),(900,115),(1200,120)])
        self.assertEqual(v,[(300,D(1)),(1200,D(1))])
        self.assertEqual(a,[])

    def test_derivative_candle_uses_sample_extrema_and_boundary(self):
        bars=candles([(300,D(1)),(600,D(-2)),(900,D(3)),(1200,D(4))],1200)
        self.assertEqual((bars[0].start,bars[0].open,bars[0].high,bars[0].low,bars[0].close,bars[0].count),
                         (0,D(1),D(3),D(-2),D(3),3))
        self.assertEqual(bars[1].start,900)
        self.assertEqual(bars[1].count,1)

    def test_short_history_is_empty_without_inventing_values(self):
        self.assertEqual(derivatives([(300,100)]),([],[]))
        self.assertEqual(candles([],300),[])
