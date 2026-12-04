import os
import sys
import tempfile
import types
import unittest

from ccai.extension.utilities import import_by_name
from ccai.extension.factory.factoryextension import FactoryExtension
from ccai.extension.factory.factoryprotocolbase import FactoryProtocolBase
from ccai.extension.factory.superfactory import (
    is_subclass_of_factory_extension,
    load_and_set_factoryextension_types,
    resolve_protocol_dispatch,
    scan_ccai_factories_namespace,
    scan_for_descendant_modules,
    SuperFactory
)



class ExampleProtocol(FactoryProtocolBase):

    factory_protocol_name = "example"

    @classmethod
    def create_thing(cls, value):
        raise NotImplementedError()

    @classmethod
    def get_type(cls):
        raise NotImplementedError()

    @classmethod
    def get_many_types(cls):
        raise NotImplementedError()


class UnmatchedProtocol(FactoryProtocolBase):
    """
        A protocol whose ``factory_protocol_name`` no test factory implements,
        used to exercise the no-match dispatch path.  Declared at module scope so
        its method ``__qualname__`` resolves the protocol class via module globals.
    """

    factory_protocol_name = "unmatched"

    @classmethod
    def create_thing(cls, value):
        raise NotImplementedError()


def make_factory(module_name: str, precedence: int, prefix: str):

    protocol_name: str = ExampleProtocol.factory_protocol_name

    module = types.ModuleType(module_name)
    code = f"""
from ccai.extension.factory.factoryextension import FactoryExtension
class {prefix}Factory(FactoryExtension):
    PRECEDENCE = {precedence}
    factory_protocol_name = '{protocol_name}'
    @classmethod
    def create_thing(cls, value):
        return '{prefix}:' + str(value)
    @classmethod
    def get_type(cls):
        return '{prefix}Type'
    @classmethod
    def get_many_types(cls):
        return ['{prefix}1', '{prefix}2']
"""
    exec(code, module.__dict__)
    sys.modules[module_name] = module
    return getattr(module, f"{prefix}Factory")



class TestSuperFactoryHelperFunctions(unittest.TestCase):

    def test_import_by_name_imports_new_module(self):
        with tempfile.TemporaryDirectory() as td:
            modfile = os.path.join(td, "dmodule.py")
            with open(modfile, "w") as f:
                f.write("value = 42\n")
            sys.path.insert(0, td)
            try:
                result = import_by_name("dmodule")
                self.assertEqual(result.value, 42)
            finally:
                sys.path.pop(0)
                sys.modules.pop("dmodule", None)

    def test_is_subclass_of_factory_extension(self):
        class Child(FactoryExtension):
            pass

        self.assertTrue(is_subclass_of_factory_extension(Child))
        self.assertFalse(is_subclass_of_factory_extension(FactoryExtension))
        self.assertFalse(is_subclass_of_factory_extension(int))

    def test_load_and_set_extension_factory_type_single(self):
        with tempfile.TemporaryDirectory() as td:
            self._write_module(
                td,
                "singlemod",
                "from ccai.extension.factory.factoryextension import FactoryExtension\n"
                "class AF(FactoryExtension):\n    pass\n",
            )
            sys.path.insert(0, td)
            try:
                classes = load_and_set_factoryextension_types("singlemod")
                self.assertEqual(len(classes), 1)
                self.assertEqual(classes[0].__name__, "AF")
            finally:
                sys.path.pop(0)
                sys.modules.pop("singlemod", None)

    def test_load_and_set_extension_factory_type_multiple(self):
        with tempfile.TemporaryDirectory() as td:
            self._write_module(
                td,
                "multimod",
                "from ccai.extension.factory.factoryextension import FactoryExtension\n"
                "class AFactory(FactoryExtension):\n    pass\n"
                "class BFactory(FactoryExtension):\n    pass\n",
            )
            sys.path.insert(0, td)
            try:
                classes = load_and_set_factoryextension_types("multimod")
                self.assertEqual(len(classes), 2)
                names = {cls.__name__ for cls in classes}
                self.assertIn("AFactory", names)
                self.assertIn("BFactory", names)
            finally:
                sys.path.pop(0)
                sys.modules.pop("multimod", None)

    def test_load_and_set_extension_factory_type_none(self):
        with tempfile.TemporaryDirectory() as td:
            self._write_module(
                td,
                "emptymod",
                "value = 1\n",
            )
            sys.path.insert(0, td)
            try:
                classes = load_and_set_factoryextension_types("emptymod")
                self.assertEqual(classes, [])
            finally:
                sys.path.pop(0)
                sys.modules.pop("emptymod", None)

    def test_scan_ccai_factories_namespace_discovers(self):
        with tempfile.TemporaryDirectory() as td:
            factories_dir = os.path.join(td, "ccai", "factories")
            os.makedirs(factories_dir)
            self._write_module(factories_dir, "example", "value = 5\n")
            sys.path.insert(0, td)
            try:
                modules = scan_ccai_factories_namespace()
                self.assertIn("ccai.factories.example", modules)
            finally:
                sys.path.pop(0)
                sys.modules.pop("ccai.factories.example", None)

    def test_scan_for_descendant_modules_builds_names(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "sub"))
            self._write_module(td, "a", "")
            self._write_module(os.path.join(td, "sub"), "b", "")
            mods = scan_for_descendant_modules(td, module_prefix="myprefix")
            self.assertIn("myprefix.a", mods)
            self.assertIn("myprefix.sub.b", mods)

    def _write_module(self, directory, name, contents):
        modfile = os.path.join(directory, f"{name}.py")
        with open(modfile, "w") as f:
            f.write(contents)
        return modfile


class TestSuperFactory(unittest.TestCase):
    """
        SuperFactory tests.
    """
    def setUp(self):
        """Create example factory modules for each test."""
        self.mod_a = "moda"
        self.mod_b = "modb"

        make_factory(self.mod_a, 10, "A")
        make_factory(self.mod_b, 5, "B")

        self.modules = [self.mod_a, self.mod_b]
        self.extra_modules = []

    def tearDown(self):
        """Remove any modules created during testing."""
        for mod in self.modules + self.extra_modules:
            sys.modules.pop(mod, None)

    def _own_factory_names(self, sf):
        """
            The names of the factories THIS test created, in the order the
            super factory holds them.

            ``SuperFactory.__init__`` always merges whatever it finds by
            scanning ``sys.path`` for ``ccai/factories`` packages, so any
            sibling package installed alongside (``codecraftai-testbase``
            ships one) contributes factories of its own.  Asserting an exact
            list would make this test depend on what else is installed;
            filtering to our own factories keeps the ordering assertion
            while tolerating ambient factories.
        """
        own = {"AFactory", "BFactory", "CFactory", "DFactory", "EFactory"}
        return [cls.__name__ for cls in sf.extension_factories if cls.__name__ in own]

    def test_init_loads_sorted_factories(self):
        sf = SuperFactory(self.modules)
        names = self._own_factory_names(sf)
        self.assertEqual(names, ["BFactory", "AFactory"])
        for mod in self.modules:
            self.assertIn(mod, sf.factory_modules)

    def test_add_factory_module(self):
        sf = SuperFactory([self.mod_a])

        mod_c = "modc"
        make_factory(mod_c, 1, "C")
        self.extra_modules.append(mod_c)

        sf.add_factory_module(mod_c)

        names = self._own_factory_names(sf)
        self.assertEqual(names, ["CFactory", "AFactory"])
        self.assertIn(mod_c, sf.factory_modules)

    def test_create_instance_by_order(self):
        sf = SuperFactory(self.modules)
        result = sf.create_instance_by_order(ExampleProtocol.create_thing, "val")
        self.assertEqual(result, "A:val")

    def test_create_instance_for_each(self):
        sf = SuperFactory(self.modules)
        result = sf.create_instance_for_each(ExampleProtocol.create_thing, "one")
        self.assertEqual(result, ["B:one", "A:one"])

    def test_get_override_types_by_order(self):
        sf = SuperFactory(self.modules)
        result = sf.get_override_types_by_order(ExampleProtocol.get_type)
        self.assertEqual(result, "AType")

    def test_iterate_override_types_for_each(self):
        sf = SuperFactory(self.modules)
        result = list(sf.iterate_override_types_for_each(ExampleProtocol.get_many_types))
        self.assertEqual(result, ["B1", "B2", "A1", "A2"])

    def test_create_instance_by_order_returns_none_when_no_factory_matches(self):
        # No loaded factory advertises the "unmatched" protocol name, so dispatch
        # must return None rather than raise.
        sf = SuperFactory(self.modules)
        result = sf.create_instance_by_order(UnmatchedProtocol.create_thing, "x")
        self.assertIsNone(result)

    def test_create_instance_for_each_empty_when_no_factory_matches(self):
        sf = SuperFactory(self.modules)
        result = sf.create_instance_for_each(UnmatchedProtocol.create_thing, "x")
        self.assertEqual(result, [])

    def test_create_instance_by_order_precedence_tie_last_inserted_wins(self):
        # Two factories at identical PRECEDENCE; the stable sort preserves
        # insertion order and create_instance_by_order takes the last match.
        mod_d = "modd"
        mod_e = "mode"
        make_factory(mod_d, 7, "D")
        make_factory(mod_e, 7, "E")
        self.extra_modules.extend([mod_d, mod_e])

        sf = SuperFactory([mod_d, mod_e])
        result = sf.create_instance_by_order(ExampleProtocol.create_thing, "v")
        self.assertEqual(result, "E:v")

    def test_resolve_protocol_dispatch_raises_when_protocol_not_in_globals(self):
        # A method whose qualname's leading component is not a name in its module
        # globals must raise a descriptive RuntimeError, not an opaque KeyError.
        def standalone():
            raise NotImplementedError()
        standalone.__qualname__ = "NoSuchProtocol.standalone"

        with self.assertRaises(RuntimeError):
            resolve_protocol_dispatch(standalone)


DEDUP_DEMO_MODULE = "ccai.factories.ccaidedupdemofactory"

DEDUP_DEMO_SOURCE = """
from ccai.extension.factory.factoryextension import FactoryExtension

class DedupDemoFactory(FactoryExtension):
    PRECEDENCE = 0
    factory_protocol_name = 'dedup-demo'
"""


class TestFactoryDiscoveryDeduplication(unittest.TestCase):
    """
        Factory discovery registers each factory module (and class) once, whatever the
        spelling of the sys.path entry and whether the module is also passed explicitly,
        and scans in sys.path order (MYT-715).
    """

    def setUp(self):
        """Create a 'ccai/factories' folder holding a demo factory module."""
        self._prev_dont_write_bytecode = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        self._tmpdir = tempfile.TemporaryDirectory()
        factories_dir = os.path.join(self._tmpdir.name, "ccai", "factories")
        os.makedirs(factories_dir)
        with open(os.path.join(factories_dir, "ccaidedupdemofactory.py"), "w") as mf:
            mf.write(DEDUP_DEMO_SOURCE)
        self._orig_sys_path = list(sys.path)

    def tearDown(self):
        """Restore sys.path and remove the demo module."""
        sys.path[:] = self._orig_sys_path
        sys.modules.pop(DEDUP_DEMO_MODULE, None)
        sys.modules.pop("ccai.factories.ccaidedupotherfactory", None)
        sys.dont_write_bytecode = self._prev_dont_write_bytecode
        self._tmpdir.cleanup()

    def _demo_registrations(self, sfactory):
        count = len([ft for ft in sfactory.extension_factories if ft.__name__ == "DedupDemoFactory"])
        return count

    def test_same_dir_two_spellings_scanned_once(self):
        sys.path.insert(0, self._tmpdir.name)
        sys.path.insert(0, self._tmpdir.name + os.sep)

        modules = scan_ccai_factories_namespace()
        self.assertEqual(modules.count(DEDUP_DEMO_MODULE), 1, msg=repr(modules))

    def test_same_dir_two_spellings_registers_factory_once(self):
        sys.path.insert(0, self._tmpdir.name)
        sys.path.insert(0, self._tmpdir.name + os.sep)

        sfactory = SuperFactory([])
        self.assertEqual(self._demo_registrations(sfactory), 1)

    def test_explicit_module_already_discovered_listed_once(self):
        sys.path.insert(0, self._tmpdir.name)

        sfactory = SuperFactory([DEDUP_DEMO_MODULE])
        self.assertEqual(sfactory.factory_modules.count(DEDUP_DEMO_MODULE), 1)

    def test_explicit_module_already_discovered_registers_once(self):
        sys.path.insert(0, self._tmpdir.name)

        sfactory = SuperFactory([DEDUP_DEMO_MODULE])
        self.assertEqual(self._demo_registrations(sfactory), 1)

    def test_scan_follows_sys_path_order(self):
        with tempfile.TemporaryDirectory() as other_dir:
            other_factories = os.path.join(other_dir, "ccai", "factories")
            os.makedirs(other_factories)
            with open(os.path.join(other_factories, "ccaidedupotherfactory.py"), "w") as mf:
                mf.write("")

            sys.path.insert(0, other_dir)
            sys.path.insert(0, self._tmpdir.name)
            first = scan_ccai_factories_namespace()

            sys.path[:] = self._orig_sys_path
            sys.path.insert(0, self._tmpdir.name)
            sys.path.insert(0, other_dir)
            second = scan_ccai_factories_namespace()

        first_order = [m for m in first if m in (DEDUP_DEMO_MODULE, "ccai.factories.ccaidedupotherfactory")]
        second_order = [m for m in second if m in (DEDUP_DEMO_MODULE, "ccai.factories.ccaidedupotherfactory")]
        self.assertEqual(
            (first_order, second_order),
            (
                [DEDUP_DEMO_MODULE, "ccai.factories.ccaidedupotherfactory"],
                ["ccai.factories.ccaidedupotherfactory", DEDUP_DEMO_MODULE],
            ),
        )


if __name__ == "__main__":
    unittest.main()
