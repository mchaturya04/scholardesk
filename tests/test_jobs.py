"""The waiting line: order, time limits, and cleaning up after someone leaves."""
import threading
import time
import pytest
from app.jobs import ModelBusy, ModelLine


def test_a_free_model_is_taken_at_once_and_given_back():
    line = ModelLine()
    with line.turn():
        assert line.busy()
    assert not line.busy()


def test_no_waiting_time_means_an_immediate_refusal():
    line = ModelLine()
    with line.turn(), pytest.raises(ModelBusy):
        with line.turn():
            pytest.fail('two jobs ran together')


def test_the_model_is_released_after_an_error():
    line = ModelLine()
    with pytest.raises(ValueError), line.turn():
        raise ValueError
    assert not line.busy()


def test_people_are_served_in_the_order_they_arrived():
    line, order = ModelLine(), []

    def visitor(name):
        with line.turn(10):
            order.append(name)

    with line.turn():
        threads = []
        for name in 'abc':
            threads.append(threading.Thread(target=visitor, args=(name,)))
            threads[-1].start()
            time.sleep(0.05)
    for thread in threads:
        thread.join(10)
    assert order == ['a', 'b', 'c']


def test_leaving_the_line_frees_the_place():
    line = ModelLine()
    with line.turn():
        waiting = line.wait(10, poll=0.01)
        assert next(waiting) == 1
        waiting.close()
        assert next(line.wait(10, poll=0.01)) == 1


def test_a_full_line_refuses_newcomers_at_once_so_the_server_keeps_free_threads():
    line = ModelLine(capacity=2)
    with line.turn():
        waiting = [line.wait(10, poll=0.01) for _ in range(2)]
        assert [next(visitor) for visitor in waiting] == [1, 2]
        with pytest.raises(ModelBusy):
            next(line.wait(10, poll=0.01))
        waiting.pop().close()
        assert next(line.wait(10, poll=0.01)) == 2
