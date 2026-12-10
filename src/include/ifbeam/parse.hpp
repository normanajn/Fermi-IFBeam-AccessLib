// Parsers for the IFBeam response formats (docs/API.md §3.2).
#ifndef IFBEAM_PARSE_HPP
#define IFBEAM_PARSE_HPP
#include <string>
#include <vector>
#include "ifbeam/export.h"
#include "ifbeam/measurement.hpp"

namespace fermi { namespace ifbeam {

enum class CsvSchema {
    Unknown,
    Variable,        // Event,Variable,Clock,Units,Value(s)
    BundleSnapshot,  // Name,Time,Clock,Units,Value(s)
    BundleInterval,  // timestamp,name,units,value(s)
    EventSnapshot    // name,clock,units,value(s)
};

// Split one CSV line honouring double quotes ("e,a9").
IFBEAM_API std::vector<std::string> split_csv_line(const std::string& line);

// Identify the schema from the header line.
IFBEAM_API CsvSchema detect_csv_schema(const std::string& header);

// Parse any of the four CSV schemas; the header is auto-detected.
// Empty fields in the value list are skipped. Throws ParseError on an
// unrecognised header. A body with only a header gives an empty Dataset.
IFBEAM_API Dataset parse_csv(const std::string& text);

// Parse <ifbeam-dataset-single-variable> XML (single time or interval).
IFBEAM_API Dataset parse_xml(const std::string& text);

// Parse the Google-Charts JSON DataTable produced with f=json.
// Values come from c[1:]; binned output (clock in seconds) is normalised to ms.
IFBEAM_API Dataset parse_json(const std::string& text);

// {"event":..,"clock":ms,"time":..} from /data/last_event_time; returns clock_ms.
IFBEAM_API long long parse_last_event_time(const std::string& text);

// Percent-encode a query-string component.
IFBEAM_API std::string url_encode(const std::string& s);

}} // namespace fermi::ifbeam
#endif
