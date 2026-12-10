#include "ifbeam/parse.hpp"
#include "ifbeam/errors.hpp"
#include "ifbeam/timeutil.hpp"

#include <cctype>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <map>
#include <memory>
#include <sstream>

namespace fermi { namespace ifbeam {

namespace {

std::string strip(const std::string& s) {
    size_t a = 0, b = s.size();
    while (a < b && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
    return s.substr(a, b - a);
}

std::string lower(std::string s) {
    for (auto& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return s;
}

bool to_double(const std::string& s, double& out) {
    const std::string t = strip(s);
    if (t.empty()) return false;
    char* end = nullptr;
    out = std::strtod(t.c_str(), &end);
    return end && *end == '\0';
}

long long to_ll(const std::string& s) {
    const std::string t = strip(s);
    char* end = nullptr;
    double v = std::strtod(t.c_str(), &end);
    if (t.empty() || !end || *end != '\0') throw ParseError("bad clock value '" + t + "'");
    return static_cast<long long>(v);
}

void add_values(Measurement& m, const std::vector<std::string>& f, size_t from) {
    for (size_t i = from; i < f.size(); ++i) {
        double v;
        if (to_double(f[i], v)) m.values.push_back(v);
    }
}

}  // namespace

std::vector<std::string> split_csv_line(const std::string& line) {
    std::vector<std::string> out;
    std::string cur;
    bool q = false;
    for (size_t i = 0; i < line.size(); ++i) {
        char c = line[i];
        if (q) {
            if (c == '"') {
                if (i + 1 < line.size() && line[i + 1] == '"') { cur += '"'; ++i; }
                else q = false;
            } else cur += c;
        } else if (c == '"') q = true;
        else if (c == ',') { out.push_back(cur); cur.clear(); }
        else if (c != '\r') cur += c;
    }
    out.push_back(cur);
    return out;
}

CsvSchema detect_csv_schema(const std::string& header) {
    auto f = split_csv_line(strip(header));
    if (f.size() < 4) return CsvSchema::Unknown;
    const std::string a = lower(strip(f[0])), b = lower(strip(f[1]));
    if (a == "event" && b == "variable") return CsvSchema::Variable;
    if (a == "name" && b == "time") return CsvSchema::BundleSnapshot;
    if (a == "timestamp" && b == "name") return CsvSchema::BundleInterval;
    if (a == "name" && b == "clock") return CsvSchema::EventSnapshot;
    return CsvSchema::Unknown;
}

Dataset parse_csv(const std::string& text) {
    Dataset out;
    std::istringstream in(text);
    std::string line;
    CsvSchema schema = CsvSchema::Unknown;
    bool have_header = false;
    while (std::getline(in, line)) {
        if (strip(line).empty()) continue;
        if (!have_header) {
            schema = detect_csv_schema(line);
            if (schema == CsvSchema::Unknown)
                throw ParseError("unrecognised IFBeam CSV header: '" + strip(line).substr(0, 120) + "'");
            have_header = true;
            continue;
        }
        auto f = split_csv_line(line);
        Measurement m;
        switch (schema) {
            case CsvSchema::Variable:  // Event,Variable,Clock,Units,Value(s)
                if (f.size() < 4) continue;
                m.event = f[0]; m.name = f[1]; m.clock_ms = to_ll(f[2]); m.units = f[3];
                add_values(m, f, 4);
                break;
            case CsvSchema::BundleSnapshot:  // Name,Time,Clock,Units,Value(s)
                if (f.size() < 4) continue;
                m.name = f[0]; m.clock_ms = to_ll(f[2]); m.units = f[3];
                add_values(m, f, 4);
                break;
            case CsvSchema::BundleInterval:  // timestamp,name,units,value(s)
                if (f.size() < 3) continue;
                m.clock_ms = to_ll(f[0]); m.name = f[1]; m.units = f[2];
                add_values(m, f, 3);
                break;
            case CsvSchema::EventSnapshot:  // name,clock,units,value(s)
                if (f.size() < 3) continue;
                m.name = f[0]; m.clock_ms = to_ll(f[1]); m.units = f[2];
                add_values(m, f, 3);
                break;
            default: break;
        }
        out.push_back(std::move(m));
    }
    if (!have_header && !strip(text).empty()) throw ParseError("no CSV header found");
    return out;
}

// ---------------------------------------------------------------- XML ----
namespace {
std::string xml_unescape(const std::string& s) {
    std::string o;
    for (size_t i = 0; i < s.size(); ++i) {
        if (s[i] == '&') {
            size_t e = s.find(';', i);
            if (e != std::string::npos) {
                std::string ent = s.substr(i + 1, e - i - 1);
                if (ent == "amp") o += '&';
                else if (ent == "lt") o += '<';
                else if (ent == "gt") o += '>';
                else if (ent == "quot") o += '"';
                else if (ent == "apos") o += '\'';
                else o += s.substr(i, e - i + 1);
                i = e;
                continue;
            }
        }
        o += s[i];
    }
    return o;
}

std::map<std::string, std::string> xml_attrs(const std::string& tag) {
    std::map<std::string, std::string> a;
    size_t i = 0;
    while (i < tag.size()) {
        size_t eq = tag.find('=', i);
        if (eq == std::string::npos) break;
        size_t ks = eq;
        while (ks > 0 && std::isspace(static_cast<unsigned char>(tag[ks - 1]))) --ks;
        size_t kb = ks;
        while (kb > 0 && !std::isspace(static_cast<unsigned char>(tag[kb - 1]))) --kb;
        std::string key = tag.substr(kb, ks - kb);
        size_t q = eq + 1;
        while (q < tag.size() && std::isspace(static_cast<unsigned char>(tag[q]))) ++q;
        if (q >= tag.size() || (tag[q] != '"' && tag[q] != '\'')) break;
        char qc = tag[q];
        size_t qe = tag.find(qc, q + 1);
        if (qe == std::string::npos) break;
        a[key] = xml_unescape(tag.substr(q + 1, qe - q - 1));
        i = qe + 1;
    }
    return a;
}
}  // namespace

Dataset parse_xml(const std::string& text) {
    Dataset out;
    if (text.find("<ifbeam-dataset") == std::string::npos) {
        if (strip(text).empty()) return out;
        throw ParseError("not an IFBeam XML dataset: '" + strip(text).substr(0, 80) + "'");
    }
    size_t pos = 0;
    while (true) {
        size_t s = text.find("<variable", pos);
        if (s == std::string::npos) break;
        size_t te = text.find('>', s);
        if (te == std::string::npos) throw ParseError("truncated XML");
        std::string tag = text.substr(s + 9, te - s - 9);
        bool selfclose = !tag.empty() && tag.back() == '/';
        auto a = xml_attrs(tag);
        Measurement m;
        m.name = a["name"]; m.event = a["event"]; m.units = a["units"];
        if (a.count("clock")) m.clock_ms = to_ll(a["clock"]);
        else if (a.count("time")) m.clock_ms = static_cast<long long>(parse_time(a["time"]) * 1000.0 + 0.5);
        if (selfclose) { pos = te + 1; out.push_back(m); continue; }
        size_t ce = text.find("</variable>", te);
        if (ce == std::string::npos) throw ParseError("unterminated <variable>");
        std::string body = xml_unescape(text.substr(te + 1, ce - te - 1));
        auto f = split_csv_line(body);
        add_values(m, f, 0);
        out.push_back(std::move(m));
        pos = ce + 11;
    }
    return out;
}

// --------------------------------------------------------------- JSON ----
namespace {
struct JVal {
    enum T { Null, Bool, Num, Str, Arr, Obj } t = Null;
    double n = 0; bool b = false; std::string s;
    std::vector<JVal> a;
    std::vector<std::pair<std::string, JVal>> o;
    const JVal* get(const std::string& k) const {
        for (auto& kv : o) if (kv.first == k) return &kv.second;
        return nullptr;
    }
};

class JParser {
public:
    explicit JParser(const std::string& s) : s_(s) {}
    JVal parse() { JVal v = value(); ws(); return v; }
private:
    const std::string& s_;
    size_t i_ = 0;
    void ws() { while (i_ < s_.size() && std::isspace(static_cast<unsigned char>(s_[i_]))) ++i_; }
    [[noreturn]] void fail(const char* what) {
        throw ParseError(std::string("JSON parse error: ") + what + " at offset " + std::to_string(i_));
    }
    JVal value() {
        ws();
        if (i_ >= s_.size()) fail("unexpected end");
        char c = s_[i_];
        JVal v;
        if (c == '{') {
            v.t = JVal::Obj; ++i_; ws();
            if (i_ < s_.size() && s_[i_] == '}') { ++i_; return v; }
            while (true) {
                ws(); if (i_ >= s_.size() || s_[i_] != '"') fail("expected key");
                std::string k = str(); ws();
                if (i_ >= s_.size() || s_[i_] != ':') fail("expected ':'");
                ++i_;
                v.o.emplace_back(k, value()); ws();
                if (i_ < s_.size() && s_[i_] == ',') { ++i_; continue; }
                if (i_ < s_.size() && s_[i_] == '}') { ++i_; break; }
                fail("expected ',' or '}'");
            }
        } else if (c == '[') {
            v.t = JVal::Arr; ++i_; ws();
            if (i_ < s_.size() && s_[i_] == ']') { ++i_; return v; }
            while (true) {
                v.a.push_back(value()); ws();
                if (i_ < s_.size() && s_[i_] == ',') { ++i_; continue; }
                if (i_ < s_.size() && s_[i_] == ']') { ++i_; break; }
                fail("expected ',' or ']'");
            }
        } else if (c == '"') {
            v.t = JVal::Str; v.s = str();
        } else if (s_.compare(i_, 4, "true") == 0) { v.t = JVal::Bool; v.b = true; i_ += 4; }
        else if (s_.compare(i_, 5, "false") == 0) { v.t = JVal::Bool; i_ += 5; }
        else if (s_.compare(i_, 4, "null") == 0) { i_ += 4; }
        else if (s_.compare(i_, 3, "NaN") == 0) { v.t = JVal::Num; v.n = std::nan(""); i_ += 3; }
        else {
            const char* b = s_.c_str() + i_;
            char* e = nullptr;
            v.n = std::strtod(b, &e);
            if (e == b) fail("bad token");
            v.t = JVal::Num; i_ += static_cast<size_t>(e - b);
        }
        return v;
    }
    std::string str() {
        std::string o; ++i_;
        while (i_ < s_.size() && s_[i_] != '"') {
            char c = s_[i_++];
            if (c == '\\' && i_ < s_.size()) {
                char e = s_[i_++];
                switch (e) {
                    case 'n': o += '\n'; break; case 't': o += '\t'; break;
                    case 'r': o += '\r'; break; case 'b': o += '\b'; break; case 'f': o += '\f'; break;
                    case 'u': {
                        unsigned cp = static_cast<unsigned>(std::strtoul(s_.substr(i_, 4).c_str(), nullptr, 16));
                        i_ += 4;
                        if (cp < 0x80) o += static_cast<char>(cp);
                        else if (cp < 0x800) { o += static_cast<char>(0xC0 | (cp >> 6)); o += static_cast<char>(0x80 | (cp & 0x3F)); }
                        else { o += static_cast<char>(0xE0 | (cp >> 12)); o += static_cast<char>(0x80 | ((cp >> 6) & 0x3F)); o += static_cast<char>(0x80 | (cp & 0x3F)); }
                        break;
                    }
                    default: o += e;
                }
            } else o += c;
        }
        if (i_ >= s_.size()) fail("unterminated string");
        ++i_;
        return o;
    }
};

std::string jstr(const JVal* v) { return v && v->t == JVal::Str ? v->s : std::string(); }
}  // namespace

Dataset parse_json(const std::string& text) {
    Dataset out;
    JVal root = JParser(text).parse();
    const JVal* rows = root.get("rows");
    if (!rows || rows->t != JVal::Arr) throw ParseError("JSON DataTable has no 'rows' array");
    for (const auto& r : rows->a) {
        Measurement m;
        m.event = jstr(r.get("event"));
        m.name = jstr(r.get("variable"));
        m.units = jstr(r.get("units"));
        const std::string t = jstr(r.get("time"));
        const JVal* clk = r.get("clock");
        // Un-binned rows carry an exact ms clock. Binned rows report seconds
        // in "clock" but keep sub-second precision in "time".
        if (clk && clk->t == JVal::Num && clk->n >= 1e11) {
            m.clock_ms = static_cast<long long>(clk->n);
        } else if (!t.empty()) {
            m.clock_ms = static_cast<long long>(std::llround(parse_time(t) * 1000.0));
        } else if (clk && clk->t == JVal::Num) {
            m.clock_ms = static_cast<long long>(clk->n * 1000.0);
        }
        const JVal* c = r.get("c");
        if (c && c->t == JVal::Arr) {
            for (size_t k = 1; k < c->a.size(); ++k) {
                const JVal* v = c->a[k].get("v");
                if (v && v->t == JVal::Num) m.values.push_back(v->n);
            }
        } else if (const JVal* v = r.get("value")) {
            if (v->t == JVal::Num) m.values.push_back(v->n);
        }
        out.push_back(std::move(m));
    }
    return out;
}

long long parse_last_event_time(const std::string& text) {
    JVal root = JParser(text).parse();
    const JVal* c = root.get("clock");
    if (!c || c->t != JVal::Num) throw ParseError("last_event_time: no 'clock' in response");
    // 'clock' is truncated to whole seconds; 'time' keeps the milliseconds.
    const JVal* tm = root.get("time");
    if (tm && tm->t == JVal::Str && !tm->s.empty()) {
        try {
            return std::llround(parse_time(tm->s, -1.0, NaiveZone::UTC) * 1000.0);
        } catch (const std::exception&) {
            // fall back to the clock field
        }
    }
    return static_cast<long long>(c->n);
}

std::string url_encode(const std::string& s) {
    static const char* hex = "0123456789ABCDEF";
    std::string o;
    for (unsigned char c : s) {
        if (std::isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') o += static_cast<char>(c);
        else { o += '%'; o += hex[c >> 4]; o += hex[c & 15]; }
    }
    return o;
}

}} // namespace fermi::ifbeam
