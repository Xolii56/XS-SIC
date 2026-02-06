# test_vjoy.py
import time
from src.engine.vjoy_driver import get_vjoy


def main():
    print("=== vJoy test (pyvjoystick) ===")
    vj = get_vjoy(1)

    print("Reset all buttons and axes...")
    vj.reset_all()
    time.sleep(0.5)

    print("Tap button 1 (100 ms)")
    vj.button_tap(1, tap_ms=100)
    time.sleep(0.4)

    print("Double tap button 2")
    vj.button_double_tap(2, tap_ms=80, gap_ms=80)
    time.sleep(0.4)

    print("Hold button 3 (500 ms)")
    vj.button_hold(3, hold_ms=500)
    time.sleep(0.4)

    print("Set Axis X to 10%")
    vj.axis_set_percent("x", 10)
    time.sleep(0.5)

    print("Increase Axis X by +20%")
    vj.axis_inc_percent("x", 20)
    time.sleep(0.5)

    print("Set Axis X to 50%")
    vj.axis_set_percent("x", 50)
    time.sleep(0.5)

    print("Set Axis Y to 75%")
    vj.axis_set_percent("y", 75)
    time.sleep(0.5)

    print("Set Axis Z to 25%")
    vj.axis_set_percent("z", 25)
    time.sleep(0.5)

    print("Set Axis Rx to 60%")
    vj.axis_set_percent("rx", 60)
    time.sleep(0.5)

    print("Set Axis Ry to 40%")
    vj.axis_set_percent("ry", 40)
    time.sleep(0.5)

    print("Reset all again")
    vj.reset_all()
    time.sleep(0.5)

    print("=== vJoy test finished ===")


if __name__ == "__main__":
    main()
