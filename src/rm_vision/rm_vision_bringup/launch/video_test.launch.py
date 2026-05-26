import os
import sys
from ament_index_python.packages import get_package_share_directory
sys.path.append(os.path.join(get_package_share_directory('rm_vision_bringup'), 'launch'))


def generate_launch_description():

    from common import launch_params, robot_state_publisher, node_params, tracker_node
    from launch_ros.actions import Node
    from launch.actions import ExecuteProcess, TimerAction, Shutdown
    from launch import LaunchDescription
    from launch.substitutions import LaunchConfiguration

    video_path = LaunchConfiguration('video_path', default='')
    camera_info_path = LaunchConfiguration(
        'camera_info_path',
        default=os.path.join(
            get_package_share_directory('rm_vision_bringup'),
            'config', 'camera_info.yaml'))

    scale = LaunchConfiguration('scale', default='0.5')

    video_node = ExecuteProcess(
        cmd=['python3', '/home/dw/ws_autoaim/tools/video_to_ros.py',
             '--video', video_path,
             '--camera-info', camera_info_path,
             '--scale', scale,
             '--loop'],
        output='both',
    )

    detector_node = Node(
        package='armor_detector',
        executable='armor_detector_node',
        emulate_tty=True,
        output='both',
        parameters=[node_params],
        arguments=['--ros-args', '--log-level',
                   'armor_detector:='+launch_params['detector_log_level']],
    )

    delay_tracker_node = TimerAction(
        period=2.0,
        actions=[tracker_node],
    )

    attacker_node = Node(
        package='vision_attacker',
        executable='vision_attacker_node',
        output='both',
        emulate_tty=True,
        parameters=[node_params],
    )

    static_tf_odom = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        arguments=['--x', '0', '--y', '0', '--z', '0',
                   '--roll', '0', '--pitch', '0', '--yaw', '0',
                   '--frame-id', 'aim_odom', '--child-frame-id', 'aim_gimbal_link'],
    )

    return LaunchDescription([
        video_node,
        static_tf_odom,
        robot_state_publisher,
        detector_node,
        delay_tracker_node,
        attacker_node,
    ])
