// Standalone tests for ffb_profiles.h: each decode against the plugin's formula.
#include "ffb_profiles.h"
#include <cassert>
#include <cmath>
#include <cstdio>
using namespace osd::ffb;
static bool near(double a, double b) { return std::fabs(a - b) < 1e-9; }
int main()
{
	// California Speed (plugin RacingFullValueActive1): 0x81-0xff from the left (+), 0x01-0x7f from the right (-)
	assert(near(torque_from(decode::signed_byte, 0xc0), (256 - 0xc0) / 126.0));
	assert(near(torque_from(decode::signed_byte, 0x40), -0x40 / 126.0));
	assert(near(torque_from(decode::signed_byte, 0x00), 0) && near(torque_from(decode::signed_byte, 0x80), 0));
	assert(near(torque_from(decode::signed_byte, 0x81), 1.0));   // 127/126 clamped
	// Cruis'n (RacingFullValueActive2): the other way round
	assert(near(torque_from(decode::signed_byte_reversed, 0xc0), -(256 - 0xc0) / 126.0));
	assert(near(torque_from(decode::signed_byte_reversed, 0x10), 0x10 / 126.0));
	// Cisco Heat shaker
	assert(torque_from(decode::shaker, 1) == 1.0 && torque_from(decode::shaker, 0) == 0.0);
	// Ace Driver (NamcoFFBActive, divide 643)
	assert(near(torque_from(decode::signed_word, 0x0100, 643), -(256 / 643.0)));
	assert(near(torque_from(decode::signed_word, 0xff00, 643), 256 / 643.0));
	assert(near(torque_from(decode::signed_word, 0x0779, 643), -1.0));     // 1913/643 clamped
	assert(near(torque_from(decode::signed_word, 0x8000, 643), 0.0));      // outside both ranges
	assert(near(torque_from(decode::signed_word, 0x0000, 643), 0.0));
	// profiles: names and clones
	assert(find_profile("crusnwld", "") && find_profile("crusnwld24", "crusnwld"));
	assert(find_profile("victlapw", "victlap") == find_profile("acedrive", ""));
	assert(find_profile("ridgerac", "")->src == source::spring);
	assert(find_profile("pacman", "") == nullptr);
	std::puts("ffb_profiles: all tests passed");
}
