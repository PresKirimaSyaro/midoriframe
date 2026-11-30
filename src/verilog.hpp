#pragma once

#include "ir.hpp"

#include <array>
#include <filesystem>
#include <string>

namespace mdr {

void emitVerilog(const ModuleIR& module, const std::filesystem::path& directory,
                 const std::filesystem::path& programImage = {});

namespace rtl {
struct PipelineLayout {
    unsigned rfPorts;
    Target target = Target::P6;
    unsigned mduLagBits = 1;
    unsigned deBits = 1;
    unsigned emBits = 1;
};

struct ControllerFiles {
    std::array<std::string, 3> stages;
    std::string decode;
};

ControllerFiles controllers(const ModuleIR& module, PipelineLayout& layout);
std::string top(const PipelineLayout& layout);
std::string hex32(std::uint32_t value);
}

} // namespace mdr

