import ast
import copy
from typing import cast

import pytest
from astunparse import unparse

from func_adl.ast.function_simplifier import FuncADLIndexError, simplify_chained_calls
from tests.util_debug_ast import normalize_ast

from .utils import reset_ast_counters, util_run_parse  # NOQA


def util_process(ast_in, ast_out):
    """Make sure ast in is the same as out after running through - this is a utility routine for
    the harness"""

    # Make sure the arguments are ok
    a_source = ast_in if isinstance(ast_in, ast.AST) else ast.parse(ast_in)
    a_expected = ast_out if isinstance(ast_out, ast.AST) else ast.parse(ast_out)

    a_updated_raw = simplify_chained_calls().visit(a_source)

    s_updated = ast.dump(
        normalize_ast().visit(copy.deepcopy(a_updated_raw)),
        annotate_fields=False,
        include_attributes=False,
    )
    s_expected = ast.dump(
        normalize_ast().visit(copy.deepcopy(a_expected)),
        annotate_fields=False,
        include_attributes=False,
    )

    print(s_updated)
    print(s_expected)
    assert s_updated == s_expected
    return a_updated_raw


def test_lambda_copy_simple():
    a, new_a = util_run_parse("lambda a: a")
    assert unparse(new_a).strip() == "(lambda arg_0: arg_0)"
    assert ast.dump(new_a) != ast.dump(a)


def test_lambda_copy_no_arg():
    a, new_a = util_run_parse("lambda: 1+1")
    assert unparse(new_a).strip() == "(lambda : (1 + 1))"
    assert a is not new_a


def test_lambda_copy_nested():
    a, new_a = util_run_parse("lambda a: (lambda b: b)(a)")
    assert unparse(new_a).strip() == "(lambda arg_0: (lambda b: b)(arg_0))"


def test_lambda_copy_nested_same_arg_name():
    a, new_a = util_run_parse("lambda a: (lambda a: a)(a)")
    assert unparse(new_a).strip() == "(lambda arg_0: (lambda a: a)(arg_0))"


def test_lambda_copy_nested_captured():
    a, new_a = util_run_parse("lambda b: (lambda a: a+b)")
    assert unparse(new_a).strip() == "(lambda arg_0: (lambda a: (a + arg_0)))"


################
# Test convolutions
def test_function_replacement():
    util_process("(lambda x: x+1)(z)", "z+1")


def test_function_convolution_2deep():
    util_process("(lambda x: x+1)((lambda y: y)(z))", "z+1")


def test_function_convolution_2deep_same_names():
    util_process("(lambda x: x+1)((lambda x: x+2)(z))", "z+2+1")


def test_function_convolution_3deep():
    util_process("(lambda x: x+1)((lambda y: y)((lambda z: z)(a)))", "a+1")


# Testing out Select from the start
#
def test_select_simple():
    # Select statement shouldn't be altered on its own.
    util_process("Select(jets, lambda j: j*2)", "Select(jets, lambda j: j*2)")


def test_select_select_convolution():
    util_process(
        "Select(Select(jets, lambda j: j*2), lambda j2: j2*2)", "Select(jets, lambda j2: j2*2*2)"
    )


def test_select_select_convolution_with_first():
    util_process(
        "Select(Select(events, lambda e: First(e.jets)), lambda j: j.pt())",
        "Select(events, lambda e: First(e.jets).pt())",
    )


def test_select_identity():
    util_process("Select(jets, lambda j: j)", "jets")


# Test out Where


def test_where_simple():
    util_process("Where(jets, lambda j: j.pt>10)", "Where(jets, lambda j: j.pt>10)")


def test_where_always_true():
    util_process("Where(jets, lambda j: True)", "jets")


def test_where_where():
    util_process(
        "Where(Where(jets, lambda j: j.pt>10), lambda j1: j1.eta < 4.0)",
        "Where(jets, lambda j: (j.pt>10) and (j.eta < 4.0))",
    )


def test_where_select():
    util_process(
        "Where(Select(jets, lambda j: j.pt), lambda p: p > 40)",
        "Select(Where(jets, lambda j: j.pt > 40), lambda k: k.pt)",
    )


def test_where_first():
    util_process(
        "Where(Select(Select(events, lambda e: First(e.jets)), "
        "lambda j: j.pt()), lambda jp: jp>40.0)",
        "Select(Where(events, "
        "lambda e: First(Select(e.jets, lambda j: j.pt())) > 40.0), "
        "lambda e1: First(Select(e1.jets, lambda j: j.pt())))",
    )


################
# Testing out SelectMany
def test_selectmany_simple():
    # SelectMany statement shouldn't be altered on its own.
    util_process("SelectMany(jets, lambda j: j.tracks)", "SelectMany(jets, lambda j: j.tracks)")


def test_selectmany_where():
    a = util_process(
        "Where(Select(SelectMany(jets, lambda j: j.tracks), " "lambda z: z.pt()), lambda k: k>40)",
        "SelectMany(jets, lambda e: Select(Where(e.tracks, "
        "lambda t: t.pt()>40), lambda k: k.pt()))",
    )
    print(ast.dump(a))
    # Make sure the z.pT() was a deep copy, not a shallow one.
    zpt_first = a.body[0].value.args[1].body.args[0].args[1].body.left
    zpt_second = a.body[0].value.args[1].body.args[1].body
    assert zpt_first is not zpt_second
    assert zpt_first.func is not zpt_second.func


def test_selectmany_select():
    # This example feels contrived, but that is because it is built to exercise just one part of
    # the transform. This feature becomes important when dealing with lists (in a monad). There is
    # a test below which combines this tranform with a tuple index, which is the common usecase
    # you see in the wild.
    util_process(
        "SelectMany(Select(events, lambda e: Select(e.jets, lambda j: j.pt())), "
        "lambda jetpts: jetpts)",
        "SelectMany(events, lambda e: Select(e.jets, lambda j: j.pt()))",
    )


def test_selectmany_selectmany():
    util_process(
        "SelectMany(SelectMany(events, lambda e: e.jets), lambda j: j.tracks)",
        "SelectMany(events, lambda e: SelectMany(e.jets, lambda j: j.tracks))",
    )


# Testing first


# Tuple tests
def test_tuple_select():
    # (t1, t2)[0] should be t1.
    util_process("(t1,t2)[0]", "t1")


def test_negative_literal_indices():
    util_process("(t1,t2)[-1]", "t2")
    util_process("[t1,t2][-2]", "t1")
    util_process("[t1,t2][+1]", "t2")
    util_process("(lambda t: t[-1])((j1, j2))", "j2")


def test_signed_indices_with_unpacking():
    util_process("(7, *('left', 'right'))[-2]", "'left'")
    util_process("[7, *('left', 'right')][-1]", "'right'")
    util_process("(7, *('left', 'right'))[-3]", "7")
    util_process("(7, *['left', 'right'], 2.0)[+2]", "'right'")
    util_process("(*xs, 7)[-1]", "7")
    util_process("(7, *[8, *xs, 9], 10)[-2]", "9")
    util_process("(7, *xs)[0]", "7")
    util_process("(7, *xs)[-2]", "(7, *xs)[-2]")
    with pytest.raises(FuncADLIndexError):
        util_process("(7, *())[-2]", "0")


def test_leave_dynamic_index_intact():
    util_process("(t1,t2)[-i]", "(t1,t2)[-i]")


def test_negative_index_past_start():
    with pytest.raises(FuncADLIndexError):
        util_process("(t1,t2)[-3]", "0")


def test_tuple_select_copy_made():
    # (t1, t2)[0] should be t1.
    root = ast.parse("(t1,t2)[0]")
    orig = root.body[0].value.value.elts[0]  # type: ignore
    r1 = util_process(root, "t1")
    assert r1.body[0].value != orig


def test_list_select():
    # [t1, t2][0] should be t1.
    util_process("[t1,t2][0]", "t1")


def test_list_select_copy_made():
    # [t1, t2][0] should be t1.
    root = ast.parse("[t1,t2][0]")
    orig = root.body[0].value.value.elts[0]  # type: ignore
    r1 = util_process(root, "t1")
    assert r1.body[0].value != orig


def test_tuple_select_past_end():
    # This should cause a crash!
    try:
        util_process("(t1,t2)[3]", "0")
        assert False
    except FuncADLIndexError:
        pass


def test_tuple_in_lambda():
    util_process("(lambda t: t[0])((j1, j2))", "j1")


def test_tuple_in_lambda_2deep():
    util_process("(lambda t: t[0])((lambda s: s[1])((j0, (j1, j2))))", "j1")


def test_tuple_around_first():
    util_process(
        "Select(events, lambda e: First(Select(e.jets, lambda j: (j, e)))[0])",
        "Select(events, lambda e: First(e.jets))",
    )


def test_tuple_in_SelectMany_Select():
    # A more common use of the SelectMany_Select transform.
    util_process(
        "SelectMany(Select(events, "
        "lambda e: (Select(e.jets, lambda j: j.pt()), e.eventNumber)), "
        "lambda jetpts: jetpts[0])",
        "SelectMany(events, lambda e: Select(e.jets, lambda j: j.pt()))",
    )


def test_tuple_with_lambda_args_duplication():
    util_process(
        "Select(Select(events, lambda e: (e.eles, e.muosn)), "
        "lambda e: e[0].Select(lambda e: e.E()))",
        "Select(events, lambda e: e.eles.Select(lambda e: e.E()))",
    )


def test_tuple_with_lambda_args_duplication_rename():
    # Note that "g" below could still be "e" and it wouldn't tickle the bug. f and e need to be
    # #different.
    util_process(
        "Select(Select(events, lambda e: (e.eles, e.muosn)), "
        "lambda f: f[0].Select(lambda g: g.E()))",
        "Select(events, lambda e: e.eles.Select(lambda e: e.E()))",
    )


# Dict tests
def test_dict_select_reference():
    # ('n1': t1, 'n2': t2').t1 should be t1.
    util_process('{"n1": t1, "n2": t2}.n1', "t1")


def test_dict_select_index():
    # ('n1': t1, 'n2': t2').t1 should be t1.
    util_process('{"n1": t1, "n2": t2}["n1"]', "t1")


def test_dict_in_lambda():
    util_process('(lambda t: t.n1)({"n1": j1, "n2": j2})', "j1")


def test_dict_around_first():
    util_process(
        'Select(events, lambda e: First(Select(e.jets, lambda j: {"j": j, "e": e})).j)',
        "Select(events, lambda e: First(e.jets))",
    )


def test_dict_is_different_attrib():
    "Make sure we are returning different ast's that have the same content"
    root = cast(ast.expr, ast.parse('{"n1": t1, "n2": t2}.n1'))
    orig_name = root.body[0].value.value.values[0]  # type: ignore
    r1 = util_process(root, "t1")

    assert r1.body[0].value != orig_name


def test_dict_is_different():
    "Make sure we are returning different ast's that have the same content"
    root = cast(ast.expr, ast.parse('{"n1": t1, "n2": t2}["n1"]'))
    orig_name = root.body[0].value.value.values[0]  # type: ignore
    r1 = util_process(root, "t1")

    assert r1.body[0].value != orig_name
