// pybind11 bindings: module fermi_ifbeam._native (optional fast path of the
// Python package). Rows are returned as tuples
//   (event: str, name: str, clock_ms: int, units: str, values: list[float])
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include "ifbeam/ifbeam.hpp"

namespace py = pybind11;
using namespace fermi::ifbeam;

namespace {
using Row = std::tuple<std::string, std::string, long long, std::string, std::vector<double>>;

std::vector<Row> rows(const Dataset& d) {
    std::vector<Row> out;
    out.reserve(d.size());
    for (const auto& m : d) out.emplace_back(m.event, m.name, m.clock_ms, m.units, m.values);
    return out;
}

// Accept str, int/float epoch seconds, datetime or date. Aware datetimes are
// converted with .timestamp(); naive datetimes and dates go through their ISO
// form so that the client's naive zone applies (as in the Python package).
std::string time_arg(const py::object& o) {
    if (o.is_none()) return "";
    if (py::isinstance<py::bool_>(o)) throw py::type_error("bool is not a time");
    if (py::isinstance<py::str>(o)) return o.cast<std::string>();
    if (py::isinstance<py::int_>(o) || py::isinstance<py::float_>(o)) return format_epoch(o.cast<double>());
    if (py::hasattr(o, "tzinfo") && !o.attr("tzinfo").is_none() && py::hasattr(o, "timestamp"))
        return format_epoch(o.attr("timestamp")().cast<double>());
    if (py::hasattr(o, "isoformat")) return o.attr("isoformat")().cast<std::string>();
    throw py::type_error("time must be str, int, float, datetime or date");
}

NaiveZone zone_arg(const py::object& z) {
    return z.is_none() ? default_naive_zone() : naive_zone_from_string(z.cast<std::string>());
}
}  // namespace

PYBIND11_MODULE(_native, m) {
    m.doc() = "C++ core of fermi_ifbeam (parsers and libcurl client)";

    auto base = py::register_exception<IFBeamError>(m, "IFBeamError", PyExc_RuntimeError);
    py::register_exception<TransportError>(m, "TransportError", base.ptr());
    auto http = py::register_exception<HTTPError>(m, "HTTPError", base.ptr());
    py::register_exception<NotFound>(m, "NotFound", http.ptr());
    py::register_exception<ParseError>(m, "ParseError", base.ptr());

    m.def("version", [] { return std::string(IFBEAM_VERSION_STRING); });
    m.def("parse_csv", [](const std::string& t) { return rows(parse_csv(t)); }, py::arg("text"),
          "Parse any IFBeam CSV schema into row tuples.");
    m.def("parse_xml", [](const std::string& t) { return rows(parse_xml(t)); }, py::arg("text"));
    m.def("parse_json", [](const std::string& t) { return rows(parse_json(t)); }, py::arg("text"));
    m.def("parse_time",
          [](py::object spec, double ref, py::object tz) { return parse_time(time_arg(spec), ref, zone_arg(tz)); },
          py::arg("spec"), py::arg("reference") = -1.0, py::arg("naive_tz") = py::none(),
          "Time spec -> epoch seconds. naive_tz: 'UTC', 'America/Chicago', 'US/Central' or None "
          "($IFBEAM_NAIVE_TZ, default America/Chicago).");
    m.def("parse_duration", &parse_duration, py::arg("text"), "'1h30m' -> 5400.0");
    m.def("utc_offset",
          [](double t, py::object tz) { return utc_offset(t, zone_arg(tz)); },
          py::arg("utc_seconds"), py::arg("naive_tz") = py::none(),
          "Offset east of UTC in seconds of the naive zone at a UTC instant.");
    m.def("default_base_urls", &default_base_urls);

    py::class_<Client>(m, "Client")
        .def(py::init([](py::object urls, double timeout, int retries, const std::string& ca, bool verify,
                            py::object tz) {
                 ClientOptions o = options_from_env();
                 if (!tz.is_none()) o.naive_zone = naive_zone_from_string(tz.cast<std::string>());
                 if (!urls.is_none()) o.base_urls = urls.cast<std::vector<std::string>>();
                 if (timeout > 0) o.timeout_seconds = timeout;
                 if (retries >= 0) o.retries = retries;
                 if (!ca.empty()) o.ca_bundle = ca;
                 o.verify_tls = verify;
                 return new Client(o);
             }),
             py::arg("base_urls") = py::none(), py::arg("timeout") = 0.0, py::arg("retries") = -1,
             py::arg("ca_bundle") = "", py::arg("verify_tls") = true, py::arg("naive_tz") = py::none())
        .def_property_readonly("base_urls", [](const Client& c) { return c.options().base_urls; })
        .def_property_readonly("naive_tz", [](const Client& c) { return naive_zone_name(c.options().naive_zone); })
        .def("get_variable",
             [](const Client& c, const std::string& v, const std::string& e, py::object t) {
                 std::string ts = time_arg(t);
                 py::gil_scoped_release nogil;
                 return rows(Dataset{c.get_variable(v, e, ts)}).front();
             },
             py::arg("var"), py::arg("event"), py::arg("t") = py::none())
        .def("get_variable_series",
             [](const Client& c, const std::string& v, const std::string& e, py::object t0, py::object t1,
                double chunk) {
                 std::string a = time_arg(t0), b = time_arg(t1);
                 py::gil_scoped_release nogil;
                 return rows(c.get_variable_series(v, e, a, b, chunk));
             },
             py::arg("var"), py::arg("event"), py::arg("t0"), py::arg("t1"), py::arg("chunk_seconds") = 0.0)
        .def("get_bundle",
             [](const Client& c, const std::string& b, py::object t) {
                 std::string ts = time_arg(t);
                 py::gil_scoped_release nogil;
                 return rows(c.get_bundle(b, ts));
             },
             py::arg("bundle"), py::arg("t") = py::none())
        .def("get_bundle_series",
             [](const Client& c, const std::string& b, py::object t0, py::object t1, double chunk) {
                 std::string a = time_arg(t0), z = time_arg(t1);
                 py::gil_scoped_release nogil;
                 return rows(c.get_bundle_series(b, a, z, chunk));
             },
             py::arg("bundle"), py::arg("t0"), py::arg("t1"), py::arg("chunk_seconds") = 0.0)
        .def("get_event_snapshot",
             [](const Client& c, const std::string& e, py::object t) {
                 std::string ts = time_arg(t);
                 py::gil_scoped_release nogil;
                 return rows(c.get_event_snapshot(e, ts));
             },
             py::arg("event"), py::arg("t") = py::none())
        .def("last_event_time", &Client::last_event_time, py::arg("event"),
             py::call_guard<py::gil_scoped_release>());
}
