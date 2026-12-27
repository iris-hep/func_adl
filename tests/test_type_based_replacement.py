import ast
import copy
import inspect
import logging
from inspect import isclass
from typing import Any, Callable, Iterable, Optional, Tuple, Type, TypeVar, Union, cast

import pytest

from func_adl import ObjectStream
from func_adl.ast.func_adl_ast_utils import change_extension_functions_to_calls
from func_adl.type_based_replacement import (
    func_adl_callable,
    func_adl_callback,
    func_adl_parameterized_call,
    register_func_adl_os_collection,
    remap_by_types,
    remap_from_lambda,
)
from func_adl.util_types import is_iterable, unwrap_iterable


class Track:
    def pt(self) -> float: ...  # noqa

    def eta(self) -> float: ...  # noqa


T = TypeVar("T")


def add_track_extra_info(s: ObjectStream[T], a: ast.Call) -> Tuple[ObjectStream[T], ast.Call]:
    s_update = s.MetaData({"t": "track stuff"})
    return s_update, a


@func_adl_callback(add_track_extra_info)
class TrackStuff:
    def pt(self) -> float: ...  # noqa

    def eta(self) -> float: ...  # noqa


class Jet:
    def pt(self) -> float: ...  # noqa

    def eta(self) -> float: ...  # noqa

    def tracks(self) -> Iterable[Track]: ...  # noqa


def ast_lambda(lambda_func: str) -> ast.Lambda:
    "Return the ast starting from the Lambda node"
    return ast.parse(lambda_func).body[0].value  # type: ignore


def add_met_extra_info(s: ObjectStream[T], a: ast.Call) -> Tuple[ObjectStream[T], ast.Call]:
    s_update = s.MetaData({"j": "pxyz stuff"})
    return s_update, a


@func_adl_callback(add_met_extra_info)
class met_extra:
    def pxy(self) -> float: ...  # noqa


def add_met_info(s: ObjectStream[T], a: ast.Call) -> Tuple[ObjectStream[T], ast.Call]:
    s_update = s.MetaData({"j": "pxy stuff"})
    return s_update, a


def add_met_method_info(s: ObjectStream[T], a: ast.Call) -> Tuple[ObjectStream[T], ast.Call]:
    s_update = s.MetaData({"j": "custom stuff"})
    return s_update, a


@func_adl_callback(add_met_info)
class met:
    def pxy(self) -> float: ...  # noqa

    def isGood(self) -> bool: ...  # noqa

    def metobj(self) -> met_extra: ...  # noqa

    @func_adl_callback(add_met_method_info)
    def custom(self) -> float: ...  # noqa


def add_collection(s: ObjectStream[T], a: ast.Call) -> Tuple[ObjectStream[T], ast.Call]:
    """Add a collection to the object stream"""
    assert isinstance(a.func, ast.Attribute)
    if a.func.attr == "Jets":
        s_update = s.MetaData({"j": "stuff"})
        return s_update, a
    elif a.func.attr == "EventNumber":
        new_call = copy.copy(a)
        new_call.args = [ast_lambda("20")]
        return s, new_call
    else:
        return s, a


class MyIterable(Iterable[T]):
    def Last(self) -> T:
        "Return the last element in the sequence"
        ...

    def Where(self, test: Callable[[T], bool]) -> Iterable[T]: ...  # noqa


@func_adl_callback(add_collection)
class Event:
    def Jets(self, bank: str = "default") -> Iterable[Jet]: ...  # noqa

    def JetsIterSub(self, bank: str = "default") -> MyIterable[Jet]: ...  # noqa

    def Jets_req(self, bank_required: str) -> Iterable[Jet]: ...  # noqa

    def MET(self) -> met: ...  # noqa

    def MET_noreturntype(self): ...  # noqa

    def Tracks(self) -> Iterable[Track]: ...  # noqa

    def TrackStuffs(self) -> Iterable[TrackStuff]: ...  # noqa

    def EventNumber(self) -> int: ...  # noqa

    def MyLambdaCallback(self, cb: Callable) -> int: ...  # noqa


def return_type_test(expr: Union[str, ast.expr], arg_type: type, expected_type: type):
    s = expr if isinstance(expr, ast.expr) else ast_lambda(expr)
    objs = ObjectStream(ast.Name(id="e", ctx=ast.Load()), arg_type)

    _, _, expr_type = remap_by_types(objs, {"e": arg_type}, s)
    assert expr_type == expected_type


def test_int():
    return_type_test("1", int, int)


def test_int_neg():
    return_type_test("-11", int, int)


def test_bool():
    return_type_test("False", int, bool)


def test_str():
    return_type_test('"hi"', int, str)


def test_float():
    return_type_test("1.5", int, float)


def test_any():
    return_type_test("e", Any, Any)  # type: ignore


def test_neg_float():
    return_type_test("-1.5", int, float)


def test_add_int():
    return_type_test("e+1", int, int)


def test_add_float():
    return_type_test("e+1.5", int, float)


def test_sub_int():
    return_type_test("e-1", int, int)


def test_sub_float():
    return_type_test("e-1.5", int, float)


def test_mul_int():
    return_type_test("e*1", int, int)


def test_mul_float():
    return_type_test("e*1.5", int, float)


def test_div_int():
    return_type_test("e/2", int, float)


def test_dib_float():
    return_type_test("e/1.5", int, float)


def test_bool_expression():
    "A bool expression"
    return_type_test("1 > 2", int, bool)


def test_bool_and_expression():
    "Using and"
    return_type_test("True and True", int, bool)


def test_bool_or_expression():
    "Using and"
    return_type_test("True or True", int, bool)


def test_abs_function_int_e():
    "A call to abs with an integer"
    return_type_test("abs(e)", int, float)


def test_abs_function_int_const():
    "A call to abs with an integer"
    return_type_test("abs(-23)", int, float)


def test_abs_function_float():
    "A call to abs with an float"
    return_type_test("abs(e)", float, float)


def test_sqrt_function_float(caplog):
    "A call to sqrt with a float"
    caplog.set_level(logging.WARNING)
    return_type_test("sqrt(e)", float, float)
    assert len(caplog.text) == 0


def test_sqrt_function_const(caplog):
    "A call to sqrt with a constant"
    caplog.set_level(logging.WARNING)
    return_type_test("sqrt(4)", int, float)
    assert len(caplog.text) == 0


def test_ifexpr_onetype():
    "A ? expression"
    return_type_test("1 if True else 2", int, int)


def test_ifexpr_onetype_twotype_math():
    "A ? expression"
    return_type_test("1 if True else 2.2", int, float)


def test_ifexpr_onetype_twotypes():
    "A ? expression"
    with pytest.raises(ValueError) as e:
        return_type_test('1 if True else "2.2"', int, float)
    assert "str" in str(e)


def test_subscript():
    return_type_test("e[0]", Iterable[int], int)


def test_subscript_any():
    return_type_test("e[0]", Any, Any)  # type: ignore


def test_ast_marked_ignore(caplog):
    "Make sure that a ast marked ignore does not generate a warning"
    a = ast.parse("donttalk").body[0].value  # type: ignore
    a._ignore = True

    with caplog.at_level(logging.WARNING):
        return_type_test(a, Any, Any)  # type: ignore

    assert len(caplog.messages) == 0


def test_collection():
    "A simple collection"
    s = ast_lambda("e.Jets('default')")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.Jets('default')"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("MetaData(e, {'j': 'stuff'})"))
    assert expr_type == Iterable[Jet]


def test_required_arg():
    "A simple collection"
    s = ast_lambda("e.Jets_req()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    with pytest.raises(ValueError) as e:
        remap_by_types(objs, {"e": Event}, s)

    message = str(e.value)
    assert "Argument 'bank_required' is required" in message
    assert "Event.Jets_req" in message
    assert "e.Jets_req()" in message


def test_collection_with_default():
    "A simple collection"
    s = ast_lambda("e.Jets()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.Jets('default')"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("MetaData(e, {'j': 'stuff'})"))
    assert expr_type == Iterable[Jet]


def test_shortcut_nested_callback():
    """When there is a simple return, like Where, make sure that lambdas
    inside the method are called"""

    s = ast_lambda("e.TrackStuffs().Where(lambda t: abs(t.pt()) > 10)")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(
        ast_lambda("e.TrackStuffs().Where(lambda t: abs(t.pt()) > 10)")
    )
    assert ast.dump(new_objs.query_ast) == ast.dump(
        ast_lambda("MetaData(e, {'t': 'track stuff'})")
    )
    assert expr_type == Iterable[TrackStuff]


def test_shortcut_2nested_callback():
    """When there is a simple return, like Where, make sure that lambdas
    inside the method are called, but double inside"""

    s = ast_lambda(
        "ds.Select(lambda e: e.TrackStuffs()).Select(lambda ts: ts.Where(lambda t: t.pt() > 10))"
    )
    objs = ObjectStream[Iterable[Event]](ast.Name(id="ds", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"ds": Iterable[Event]}, s)

    assert ast.dump(new_s) == ast.dump(
        ast_lambda(
            "ds.Select(lambda e: e.TrackStuffs())"
            ".Select(lambda ts: ts.Where(lambda t: t.pt() > 10))"
        )
    )
    assert ast.dump(new_objs.query_ast) == ast.dump(
        ast_lambda("MetaData(ds, {'t': 'track stuff'})")
    )
    assert expr_type == Iterable[Iterable[TrackStuff]]


def test_collection_First(caplog):
    "A simple collection"
    caplog.set_level(logging.WARNING)

    s = ast_lambda("e.Jets().First()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    _, _, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Jet

    assert len(caplog.text) == 0


@pytest.mark.parametrize(
    "expression, expected_type",
    [
        ("e.Jets().Last()", Jet),
        ("e.Jets().Last().pt()", float),
        ("e.Jets().Select(lambda j: j.pt()).Last()", float),
        ("e.Jets().Skip(1)", Iterable[Jet]),
        ("e.Jets().Take(2)", Iterable[Jet]),
        (
            "e.Jets().Where(lambda j: j.pt() > 10).Skip(1).Take(2)" ".Select(lambda j: j.pt())",
            Iterable[float],
        ),
        (
            "e.Jets().Select(lambda j: j.pt()).Take(2).Skip(1).Where(lambda p: p > 10)",
            Iterable[float],
        ),
    ],
)
def test_collection_last_skip_take(expression, expected_type, caplog):
    stream = ObjectStream(ast.Name(id="events"), Event)
    result = stream.Select(f"lambda e: {expression}")
    assert result.item_type == expected_type
    assert not caplog.text


def test_collection_slice_captured_counts(caplog):
    skip, take = -1, 2
    stream = ObjectStream(ast.Name(id="events"), Event)
    result = stream.Select(lambda e: e.Jets().Skip(n=skip).Take(n=take).Last().pt())
    assert result.item_type == float
    counts = {
        node.func.attr: ast.literal_eval(node.args[0])
        for node in ast.walk(result.query_ast)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ("Skip", "Take")
    }
    assert counts == {"Skip": -1, "Take": 2}
    assert not caplog.text


@pytest.mark.parametrize(
    "operation",
    [
        "Last(n=1)",
        "Last(1)",
        "Skip(2, n=3)",
        "Take(2, n=3)",
        "Skip(n=2, n=3)",
        "Take(2, unexpected=3)",
        "Skip(1, 2)",
    ],
)
def test_collection_sequence_invalid_arguments(operation):
    expression = f"e.Jets('default').{operation}"
    stream = ObjectStream(ast.Name(id="events"), Event)
    with pytest.raises(ValueError) as error:
        stream.Select(f"lambda e: {expression}")
    assert expression in str(error.value)


@pytest.mark.parametrize("operation", ["Skip", "Take"])
@pytest.mark.parametrize("typed", [False, True])
@pytest.mark.parametrize("count", [-1, 0, 2])
def test_captured_keyword_count_normalization(operation, typed, count):
    stream = ObjectStream(ast.Name(id="events"), Event if typed else Any)
    if operation == "Skip":
        result = stream.Select(lambda e: e.Jets().Skip(n=count))
    else:
        result = stream.Select(lambda e: e.Jets().Take(n=count))
    normalized = change_extension_functions_to_calls(result.query_ast)
    calls = [
        node
        for node in ast.walk(normalized)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == operation
    ]
    assert len(calls) == 1
    assert ast.literal_eval(calls[0].args[1]) == count
    assert not calls[0].keywords


def test_collection_len(caplog):
    "Make sure `len` is properly typed"
    s = ast_lambda("len(e.Jets('default'))")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == int
    assert len(caplog.text) == 0


def test_collection_Custom_Method_int(caplog):
    "A custom collection method not pre-given"
    caplog.set_level(logging.WARNING)

    M = TypeVar("M")

    @register_func_adl_os_collection
    class CustomCollection(ObjectStream[M]):
        def __init__(self, a: ast.AST, item_type: Optional[Type] = None):
            super().__init__(a, item_type)  # type: ignore

        def MyFirst(self) -> int: ...  # noqa

    s = ast_lambda("e.Jets().MyFirst()")
    objs = CustomCollection[Event](ast.Name(id="e", ctx=ast.Load()), Event)

    _, _, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == int

    assert len(caplog.text) == 0


def test_collection_Custom_Method_multiple_args(caplog):
    "A custom collection method not pre-given"
    caplog.set_level(logging.WARNING)

    M = TypeVar("M")

    @register_func_adl_os_collection
    class CustomCollection(ObjectStream[M]):
        def __init__(self, a: ast.AST, item_type=Any):
            super().__init__(a, item_type)  # type: ignore

        def MyFirst(self, arg1: int, arg2: int) -> int: ...  # noqa

    s = ast_lambda("e.Jets().MyFirst(1,3)")
    objs = CustomCollection[Event](ast.Name(id="e", ctx=ast.Load()))

    _, _, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == int

    assert len(caplog.text) == 0


def test_collection_Custom_Method_default(caplog):
    "A custom collection method not pre-given"
    caplog.set_level(logging.WARNING)

    M = TypeVar("M")

    @register_func_adl_os_collection
    class CustomCollection_default(ObjectStream[M]):
        def __init__(self, a: ast.expr, item_type):
            super().__init__(a, item_type)

        def MyTake(self, n: int = 5) -> ObjectStream[M]: ...  # noqa

    s = ast_lambda("e.Jets().MyTake()")
    objs = CustomCollection_default[Event](ast.Name(id="e", ctx=ast.Load()), Event)

    _, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == ObjectStream[Jet]
    assert ast.dump(new_s) == ast.dump(ast_lambda("e.Jets('default').MyTake(5)"))

    assert len(caplog.text) == 0


def test_collection_Custom_Method_Jet(caplog):
    "A custom collection method not pre-given"
    caplog.set_level(logging.WARNING)

    M = TypeVar("M")

    class CustomCollection_Jet(ObjectStream[M]):
        def __init__(self, a: ast.expr, item_type):
            super().__init__(a, item_type)

        def MyFirst(self) -> M: ...  # noqa

    register_func_adl_os_collection(CustomCollection_Jet)

    s = ast_lambda("e.Jets().MyFirst()")
    objs = CustomCollection_Jet[Event](ast.Name(id="e", ctx=ast.Load()), Event)

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Jet

    assert len(caplog.text) == 0


def test_collection_CustomIterable(caplog):
    "A simple collection from an iterable with its own defined terminals"
    caplog.set_level(logging.WARNING)

    s = ast_lambda("e.JetsIterSub().Last()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Jet

    assert len(caplog.text) == 0


def test_collection_CustomIterable_fallback(caplog):
    "A simple collection from an iterable with its own defined terminals"
    caplog.set_level(logging.WARNING)

    s = ast_lambda("e.JetsIterSub().Where(lambda j: j.pt() > 10)")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[Jet]

    assert len(caplog.text) == 0


def test_collection_lambda_not_followed(caplog):
    "Warn if a lambda is not tracked"
    caplog.set_level(logging.WARNING)

    s = ast_lambda("e.MyLambdaCallback(lambda f: True)")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == int

    assert "lambda" in caplog.text.lower()
    assert "MyLambdaCallback" in caplog.text


def test_collection_Where(caplog):
    "A simple collection"
    caplog.set_level(logging.WARNING)

    s = ast_lambda("e.Jets().Where(lambda f: True)")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[Jet]

    assert len(caplog.text) == 0


def test_collection_Select(caplog):
    "A simple collection"
    caplog.set_level(logging.WARNING)

    s = ast_lambda("e.Jets().Select(lambda j: j.pt())")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[float]

    assert len(caplog.text) == 0


@pytest.mark.parametrize("select_value, expected_type", [(2, int), (2.0, float)])
def test_collection_Select_const_types_param(caplog, select_value, expected_type):
    "A simple collection"
    caplog.set_level(logging.WARNING)

    s = ast_lambda(f"e.Jets().Select(lambda j: {select_value})")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[expected_type]

    assert len(caplog.text) == 0


def test_collection_Select_const_calc(caplog):
    "A simple collection"
    caplog.set_level(logging.WARNING)

    s = ast_lambda("e.Jets().Select(lambda j: len(e.Jets()))")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[int]

    assert len(caplog.text) == 0


def test_dictionary():
    "Make sure that dictionaries turn into named types"

    s = ast_lambda("{'jets': e.Jets()}")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    # Fix to look for the named class with the correct types.
    assert isclass(expr_type)
    sig = inspect.signature(expr_type.__init__)
    assert len(sig.parameters) == 2
    assert "jets" in sig.parameters
    j_info = sig.parameters["jets"]
    assert str(j_info.annotation) == "typing.Iterable[tests.test_type_based_replacement.Jet]"


def test_dictionary_sequence():
    "Check that we can type-follow through dictionaries"

    s = ast_lambda("{'jets': e.Jets()}.jets.Select(lambda j: j.pt())")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[float]


def test_dictionary_sequence_slice():
    "Check that we can type-follow through dictionaries"

    s = ast_lambda("{'jets': e.Jets()}['jets'].Select(lambda j: j.pt())")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[float]


def test_dictionary_bad_key():
    "Check that we can type-follow through dictionaries"

    with pytest.raises(ValueError) as e:
        s = ast_lambda("{'jets': e.Jets()}.jetsss.Select(lambda j: j.pt())")
        objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

        new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert "jetsss" in str(e)


def test_dictionary_Zip_key():
    "Check that type follow from a dictionary through a Zip works"

    s = ast_lambda("""({
        'jet_pt':  e.Jets().Select(lambda j: j.pt()),
        'jet_eta': e.Jets().Select(lambda j: j.eta())}
        .Zip()
        .Select(lambda j: j.pt()))""")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Any


def test_dictionary_through_Select():
    """Make sure the Select statement carries the typing all the way through"""

    s = ast_lambda("e.Jets().Select(lambda j: {'pt': j.pt(), 'eta': j.eta()})")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    _, _, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert is_iterable(expr_type)
    obj_itr = unwrap_iterable(expr_type)
    assert isclass(obj_itr)
    sig = inspect.signature(obj_itr.__init__)
    assert len(sig.parameters) == 3
    assert "pt" in sig.parameters
    j_info = sig.parameters["pt"]
    assert j_info.annotation == float


def test_dictionary_through_Select_reference():
    """Make sure the Select statement carries the typing all the way through,
    including a later reference"""

    s = ast_lambda(
        "e.Jets().Select(lambda j: {'pt': j.pt(), 'eta': j.eta()}).Select(lambda info: info.pt)"
    )
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    _, _, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[float]


def test_dictionary_through_Select_reference_slice():
    """Make sure the Select statement carries the typing all the way through,
    including a later reference"""

    s = ast_lambda(
        "e.Jets().Select(lambda j: {'pt': j.pt(), 'eta': j.eta()}).Select(lambda info: info['pt'])"
    )
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    _, _, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[float]


def test_indexed_tuple():
    "Check that we can type-follow through tuples"

    s = ast_lambda("(e.Jets(),)[0].Select(lambda j: j.pt())")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[float]


def test_indexed_tuple_from_end():
    s = ast_lambda("(e.Jets(), 0)[-2].Select(lambda j: j.pt())")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))
    _, _, expr_type = remap_by_types(objs, {"e": Event}, s)
    assert expr_type == Iterable[float]


@pytest.mark.parametrize("index", [3, -3])
def test_indexed_tuple_out_of_bounds(index):
    "Reject indices outside either end of a tuple."

    with pytest.raises(ValueError) as e:
        s = ast_lambda(f"(e.Jets(),)[{index}].Select(lambda j: j.pt())")
        objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

        new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert str(index) in str(e)


def test_indexed_tuple_with_unpacking():
    objs = ObjectStream(ast.Name(id="events", ctx=ast.Load()), item_type=Event)
    assert objs.Select("lambda e: (7, *('left', 'right'))[-2]").item_type is str
    assert objs.Select("lambda e: (7, *('left', 'right'))[-3]").item_type is int
    assert objs.Select("lambda e: (*e.Jets(), 7)[-1]").item_type is int
    with pytest.raises(ValueError, match="Index -2 out of range"):
        objs.Select("lambda e: (7, *())[-2]")
    with pytest.raises(ValueError, match="depends on unpacked values"):
        objs.Select("lambda e: (7, *e.Jets())[-2]")


def test_indexed_tuple_bad_slice():
    "Check that we can type-follow through dictionaries"

    with pytest.raises(ValueError) as e:
        s = ast_lambda("(e.Jets(),)[0:1].Select(lambda j: j.pt())")
        objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

        new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert "is not valid" in str(e)


def test_collection_Select_meta(caplog):
    "A simple collection"
    caplog.set_level(logging.WARNING)

    s = ast_lambda("e.TrackStuffs().Select(lambda t: t.pt())")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == Iterable[float]
    assert ast.dump(new_objs.query_ast) == ast.dump(
        ast_lambda("MetaData(e, {'t': 'track stuff'})")
    )

    assert len(caplog.text) == 0


def test_method_on_collection():
    "Call a method that requires some special stuff on a returend object"
    s = ast_lambda("e.MET().pxy()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.MET().pxy()"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("MetaData(e, {'j': 'pxy stuff'})"))
    assert expr_type == float


def test_method_callback():
    "Call a method that requires some special stuff on a returend object"
    s = ast_lambda("e.MET().custom()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.MET().custom()"))
    assert ast.dump(new_objs.query_ast) == ast.dump(
        ast_lambda("MetaData(MetaData(e, {'j': 'pxy stuff'}), {'j': 'custom stuff'})")
    )
    assert expr_type == float


def test_method_on_collection_bool():
    "Call a method that requires some special stuff on a returend object"
    s = ast_lambda("e.MET().isGood()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    _, _, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert expr_type == bool


def test_method_on_method_on_collection():
    "Call a method that requires some special stuff on a returend object"
    s = ast_lambda("e.MET().metobj().pxy()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()), Event)

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.MET().metobj().pxy()"))
    assert ast.dump(new_objs.query_ast) == ast.dump(
        ast_lambda("MetaData(MetaData(e, {'j': 'pxy stuff'}), {'j': 'pxyz stuff'})")
    )
    assert expr_type == float


def test_method_modify_ast():
    "Call a method that requires some special stuff on a returend object"
    s = ast_lambda("e.EventNumber()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.EventNumber(20)"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("e"))
    assert expr_type == int


def test_method_with_no_return_type(caplog):
    "A simple collection"
    caplog.set_level(logging.WARNING)
    s = ast_lambda("e.MET_noreturntype().pxy()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.MET_noreturntype().pxy()"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("e"))
    assert expr_type == Any
    assert "MET_noreturntype" in caplog.text


def test_method_with_no_prototype(caplog):
    "A simple collection"
    caplog.set_level(logging.WARNING)
    s = ast_lambda("e.MET_bogus().pxy()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.MET_bogus().pxy()"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("e"))
    assert expr_type == Any
    assert "MET_bogus" in caplog.text


def test_math_method(caplog):
    "A simple collection"
    caplog.set_level(logging.WARNING)
    s = ast_lambda("abs(e.MET.pxy())")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert len(caplog.text) == 0


def test_method_with_no_inital_type(caplog):
    "A simple collection"
    caplog.set_level(logging.WARNING)
    s = ast_lambda("e.MET_bogus().pxy()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Any}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.MET_bogus().pxy()"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("e"))
    assert expr_type == Any
    assert len(caplog.text) == 0


def test_bogus_method():
    "A method that is not typed"
    s = ast_lambda("e.Jetsss('default')")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.Jetsss('default')"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("e"))
    assert expr_type == Any


def test_plain_object_method():
    "A method that is not typed"
    s = ast_lambda("j.pt()")
    objs = ObjectStream[Jet](ast.Name(id="j", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"j": Jet}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("j.pt()"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("j"))
    assert expr_type == float


def test_function_with_processor():
    "Define a function we can use"

    def MySqrtProcessor(s: ObjectStream[T], a: ast.Call) -> Tuple[ObjectStream[T], ast.Call]:
        new_s = s.MetaData({"j": "func_stuff"})
        return new_s, a

    @func_adl_callable(MySqrtProcessor)
    def MySqrt(x: float) -> float: ...  # noqa

    s = ast_lambda("MySqrt(2)")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()), item_type=Event)

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("MySqrt(2)"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("MetaData(e, {'j': 'func_stuff'})"))
    assert new_objs.item_type == Event
    assert expr_type == float


def test_function_with_simple():
    "Define a function we can use"

    @func_adl_callable()
    def MySqrt(x: float) -> float: ...  # noqa

    s = ast_lambda("MySqrt(2)")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("MySqrt(2)"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("e"))
    assert expr_type == float


def test_function_with_missing_arg():
    "Define a function we can use"

    @func_adl_callable()
    def MySqrt(my_x: float) -> float: ...  # noqa

    s = ast_lambda("MySqrt()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    with pytest.raises(ValueError) as e:
        remap_by_types(objs, {"e": Event}, s)

    assert "my_x" in str(e)


def test_function_with_default():
    "Define a function we can use"

    @func_adl_callable()
    def MySqrt(x: float = 20) -> float: ...  # noqa

    s = ast_lambda("MySqrt()")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("MySqrt(20)"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("e"))
    assert expr_type == float


def test_function_with_default_inside():
    "A function with a default arg that is inside a select"

    @func_adl_callable()
    def MySqrt(x: float = 20) -> float: ...  # noqa

    s = ast_lambda("e.Jets().Select(lambda j: MySqrt())")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(
        ast_lambda("e.Jets('default').Select(lambda j: MySqrt(20))")
    )
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("MetaData(e, {'j': 'stuff'})"))
    assert expr_type == Iterable[float]


def test_function_with_keyword():
    "Define a function we can use"

    @func_adl_callable()
    def MySqrt(x: float = 20) -> float: ...  # noqa

    s = ast_lambda("MySqrt(x=15)")
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": Event}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("MySqrt(15)"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("e"))
    assert expr_type == float


def test_remap_lambda_helper():
    "Test simple usage of helper function"
    s = cast(ast.Lambda, ast_lambda("lambda e: e.Jets('default')"))
    objs = ObjectStream[Event](ast.Name(id="e", ctx=ast.Load()), item_type=Event)

    new_objs, new_s, rtn_type = remap_from_lambda(objs, s, {})

    assert ast.dump(new_s) == ast.dump(ast_lambda("lambda e: e.Jets('default')"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("MetaData(e, {'j': 'stuff'})"))
    assert new_objs.item_type == Event
    assert rtn_type == Iterable[Jet]


def test_remap_lambda_subclass():
    "When objectstream is another class"

    class MyStream(ObjectStream[T]):
        def __init__(self, c, item_type: Type):
            super().__init__(c, item_type)

    s = cast(ast.Lambda, ast_lambda("lambda e: e.Jets('default')"))
    objs = MyStream[Event](ast.Name(id="e", ctx=ast.Load()), Event)

    new_objs, new_s, rtn_type = remap_from_lambda(objs, s, {})

    assert ast.dump(new_s) == ast.dump(ast_lambda("lambda e: e.Jets('default')"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("MetaData(e, {'j': 'stuff'})"))
    assert rtn_type == Iterable[Jet]


def test_index_callback_1arg():
    "Indexed callback - make sure arg is passed correctly"

    param_1_capture = None

    def my_callback(
        s: ObjectStream[T], a: ast.Call, param_1: str
    ) -> Tuple[ObjectStream[T], ast.Call, Type]:
        nonlocal param_1_capture
        param_1_capture = param_1
        return (s.MetaData({"k": "stuff"}), a, float)

    class TEvent:
        @func_adl_parameterized_call(my_callback)
        @property
        def info(self): ...  # noqa

    s = ast_lambda("e.info['fork'](55)")
    objs = ObjectStream[TEvent](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": TEvent}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.info(55)"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("MetaData(e, {'k': 'stuff'})"))
    assert expr_type == float
    assert param_1_capture == "fork"


def test_callback_arg_missing():
    "Indexed callback - make sure error message is sensible with missing []"

    param_1_capture = None

    def my_callback(
        s: ObjectStream[T], a: ast.Call, param_1: str
    ) -> Tuple[ObjectStream[T], ast.Call, Type]:
        nonlocal param_1_capture
        param_1_capture = param_1
        return (s.MetaData({"k": "stuff"}), a, float)

    class TEvent:
        @func_adl_parameterized_call(my_callback)
        @property
        def info(self): ...  # noqa

    s = ast_lambda("e.info(55)")
    objs = ObjectStream[TEvent](ast.Name(id="e", ctx=ast.Load()))

    with pytest.raises(ValueError) as e:
        remap_by_types(objs, {"e": TEvent}, s)

    assert "info" in str(e)


class NameToConstantTransformer(ast.NodeTransformer):
    def __init__(self, target_id, replacement_value):
        self.target_id = target_id
        self.replacement_value = replacement_value

    def visit_Name(self, node):
        if node.id == self.target_id:
            return ast.Constant(value=self.replacement_value)
        return node


def replace_name_with_constant(tree, target_id, replacement_value):
    transformer = NameToConstantTransformer(target_id, replacement_value)
    return transformer.visit(tree)


def test_index_callback_1arg_type():
    "Indexed callback - make sure arg is passed correctly when there is a type"

    param_1_capture = None

    def my_callback(
        s: ObjectStream[T], a: ast.Call, param_1: str
    ) -> Tuple[ObjectStream[T], ast.Call, Type]:
        nonlocal param_1_capture
        param_1_capture = param_1
        return (s.MetaData({"k": "stuff"}), a, float)

    class TEvent:
        @func_adl_parameterized_call(my_callback)
        @property
        def info(self): ...  # noqa

    s = ast_lambda("e.info[int](55)")
    s = replace_name_with_constant(s, "int", int)

    objs = ObjectStream[TEvent](ast.Name(id="e", ctx=ast.Load()))

    new_objs, new_s, expr_type = remap_by_types(objs, {"e": TEvent}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.info(55)"))
    assert ast.dump(new_objs.query_ast) == ast.dump(ast_lambda("MetaData(e, {'k': 'stuff'})"))
    assert expr_type == float
    assert param_1_capture == int


def test_index_callback_2arg():
    "Indexed callback - make sure 2 args are passed correctly"

    param_1_capture = None

    def my_callback(
        s: ObjectStream[T], a: ast.Call, param_1: str
    ) -> Tuple[ObjectStream[T], ast.Call, Type]:
        nonlocal param_1_capture
        param_1_capture = param_1
        return (s.MetaData({"k": "stuff"}), a, float)

    class TEvent:
        @func_adl_parameterized_call(my_callback)
        @property
        def info(self): ...  # noqa

    s = ast_lambda("e.info['fork', 22](55)")
    objs = ObjectStream[TEvent](ast.Name(id="e", ctx=ast.Load()))

    remap_by_types(objs, {"e": TEvent}, s)

    assert param_1_capture == ("fork", 22)


def test_index_callback_modify_ast():
    "Indexed callback - make ast can be correctly modified"

    def my_callback(
        s: ObjectStream[T], a: ast.Call, param_1: str
    ) -> Tuple[ObjectStream[T], ast.Call, Type]:
        new_a = copy.copy(a)
        assert isinstance(a.func, ast.Attribute)
        new_a.func = ast.Attribute(value=a.func.value, attr="dude", ctx=a.func.ctx)

        return (s, new_a, float)

    class TEvent:
        @func_adl_parameterized_call(my_callback)
        @property
        def info(self): ...  # noqa

    s = ast_lambda("e.info['fork'](55)")
    objs = ObjectStream[TEvent](ast.Name(id="e", ctx=ast.Load()))

    _, new_s, _ = remap_by_types(objs, {"e": TEvent}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.dude(55)"))


def test_index_callback_modify_ast_nested():
    "Indexed callback - make ast can be correctly modified when nested in a Select"

    def my_callback(
        s: ObjectStream[T], a: ast.Call, param_1: str
    ) -> Tuple[ObjectStream[T], ast.Call, Type]:
        new_a = copy.copy(a)
        assert isinstance(a.func, ast.Attribute)
        new_a.func = ast.Attribute(value=a.func.value, attr="dude", ctx=a.func.ctx)

        return (s, new_a, float)

    class MyJet:
        @func_adl_parameterized_call(my_callback)
        @property
        def info(self): ...  # noqa

    class TEvent:
        def Jets(self) -> Iterable[MyJet]: ...  # noqa

    s = ast_lambda("e.Jets().Select(lambda j: j.info['fork'](55))")
    objs = ObjectStream[TEvent](ast.Name(id="e", ctx=ast.Load()))

    _, new_s, _ = remap_by_types(objs, {"e": TEvent}, s)

    assert ast.dump(new_s) == ast.dump(ast_lambda("e.Jets().Select(lambda j: j.dude(55))"))


def test_index_callback_on_method():
    "Add the decorator to the wrong type of thing."

    param_1_capture = None

    with pytest.raises(ValueError) as e:

        def my_callback(
            s: ObjectStream[T], a: ast.Call, param_1: str
        ) -> Tuple[ObjectStream[T], ast.Call, Type]:
            nonlocal param_1_capture
            param_1_capture = param_1
            return (s.MetaData({"k": "stuff"}), a, float)

        class TEvent:
            @func_adl_parameterized_call(my_callback)
            def info(self): ...  # noqa

    assert "info" in str(e)


def test_index_callback_bad_prop():
    "Indexed callback - make sure arg is passed correctly"

    param_1_capture = None

    def my_callback(
        s: ObjectStream[T], a: ast.Call, param_1: str
    ) -> Tuple[ObjectStream[T], ast.Call, Type]:
        nonlocal param_1_capture
        param_1_capture = param_1
        return (s.MetaData({"k": "stuff"}), a, float)

    class TEvent:
        @func_adl_parameterized_call(my_callback)
        @property
        def info(self): ...  # noqa

    s = ast_lambda("e.infoo['fork'](55)")
    objs = ObjectStream[TEvent](ast.Name(id="e", ctx=ast.Load()))
    with pytest.raises(AttributeError) as e:
        remap_by_types(objs, {"e": TEvent}, s)

    assert "infoo" in str(e)
    assert "TEvent" in str(e)


def test_index_callback_prop_not_dec():
    "Indexed callback - make sure arg is passed correctly"

    class TEvent:
        @property
        def info(self): ...  # noqa

    s = ast_lambda("e.info['fork'](55)")
    objs = ObjectStream[TEvent](ast.Name(id="e", ctx=ast.Load()))
    with pytest.raises(ValueError) as e:
        remap_by_types(objs, {"e": TEvent}, s)

    assert "info" in str(e)
    assert "TEvent" in str(e)


def test_index_callback_prop_index_bad():
    "Indexed callback - make sure arg is passed correctly"

    class TEvent:
        @property
        def info(self): ...  # noqa

    s = ast_lambda("e.info['fork':'dork'](55)")
    objs = ObjectStream[TEvent](ast.Name(id="e", ctx=ast.Load()))
    with pytest.raises(ValueError) as e:
        remap_by_types(objs, {"e": TEvent}, s)

    assert "info" in str(e)
    assert "TEvent" in str(e)
    assert "index" in str(e)
