// Copyright (C) 2022 ChenJun
// Copyright (C) 2024 Zheng Yu
// Licensed under the MIT License.

#include "armor_tracker/extended_kalman_filter.hpp"

#include <angles/angles.h>

namespace rm_auto_aim
{
ExtendedKalmanFilter::ExtendedKalmanFilter(
  const VecVecFunc & f, const VecVecFunc & h, const VecMatFunc & j_f, const VecMatFunc & j_h,
  const VecMatFunc & u_q, const VecMatFunc & u_r, const Eigen::MatrixXd & P0)
: f(f),
  h(h),
  jacobian_f(j_f),
  jacobian_h(j_h),
  update_Q(u_q),
  update_R(u_r),
  P0(P0),
  P_post(P0),
  n(P0.rows()),
  I(Eigen::MatrixXd::Identity(n, n)),
  x_pri(Eigen::VectorXd::Zero(n)),
  x_post(Eigen::VectorXd::Zero(n))
{
}

void ExtendedKalmanFilter::setState(const Eigen::VectorXd & x0)
{
  x_post = x0;
  x_pri = x0;
  P_post = P0;
  P_pri = P0;
}

Eigen::VectorXd ExtendedKalmanFilter::predict()
{
  F = jacobian_f(x_post);
  Q = update_Q(x_post);

  x_pri = f(x_post);
  P_pri = F * P_post * F.transpose() + Q;

  // Keep the filter internally consistent when no measurement is available before next predict().
  x_post = x_pri;
  P_post = P_pri;

  return x_pri;
}

Eigen::VectorXd ExtendedKalmanFilter::update(const Eigen::VectorXd & z)
{
  H = jacobian_h(x_pri);
  R = update_R(z);

  Eigen::VectorXd innovation = z - h(x_pri);
  // measurement(3) is yaw. Use shortest angular distance to avoid ±pi discontinuity.
  innovation(3) = angles::shortest_angular_distance(h(x_pri)(3), z(3));

  const Eigen::MatrixXd S = H * P_pri * H.transpose() + R;
  K = P_pri * H.transpose() * S.inverse();
  x_post = x_pri + K * innovation;
  P_post = (I - K * H) * P_pri * (I - K * H).transpose() + K * R * K.transpose();

  // Keep the yaw state continuous with respect to the predicted yaw.
  x_post(6) = x_pri(6) + angles::shortest_angular_distance(x_pri(6), x_post(6));

  return x_post;
}

}  // namespace rm_auto_aim
