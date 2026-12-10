/* Symbol export macro for the ifbeam_access library (C and C++). */
#ifndef IFBEAM_EXPORT_H
#define IFBEAM_EXPORT_H
#if defined(_WIN32) && defined(IFBEAM_SHARED)
#  if defined(IFBEAM_BUILDING)
#    define IFBEAM_API __declspec(dllexport)
#  else
#    define IFBEAM_API __declspec(dllimport)
#  endif
#elif defined(__GNUC__) || defined(__clang__)
#  define IFBEAM_API __attribute__((visibility("default")))
#else
#  define IFBEAM_API
#endif
#define IFBEAM_VERSION_STRING "0.1.0"
#endif
