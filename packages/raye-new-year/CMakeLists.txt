cmake_minimum_required(VERSION 3.22)
project(raye-new-year VERSION 1.0.1 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
add_compile_options(-Wall -Wextra)
add_compile_definitions(QT_NO_CAST_FROM_ASCII QT_NO_KEYWORDS)

include(GNUInstallDirs)
include(CTest)
find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Qml Quick DBus)

add_library(moments STATIC src/moments.cpp src/release.cpp src/streams.cpp)
target_include_directories(moments PUBLIC src)
target_link_libraries(moments PUBLIC Qt6::Core)

if(BUILD_TESTING)
    find_package(Qt6 REQUIRED COMPONENTS Test)
    add_executable(tst_moments tests/tst_moments.cpp)
    target_link_libraries(tst_moments PRIVATE moments Qt6::Test)
    add_test(NAME moments COMMAND tst_moments)
    add_executable(tst_release tests/tst_release.cpp)
    target_link_libraries(tst_release PRIVATE moments Qt6::Test)
    add_test(NAME release COMMAND tst_release)
    add_executable(tst_streams tests/tst_streams.cpp)
    target_link_libraries(tst_streams PRIVATE moments Qt6::Test)
    add_test(NAME streams COMMAND tst_streams)
endif()

option(ONLY_LOGIC "Build only the time logic and its tests" OFF)
if(ONLY_LOGIC)
    return()
endif()

find_package(KF6I18n REQUIRED)
find_package(KF6Config REQUIRED)
find_package(KF6IdleTime REQUIRED)
find_package(LayerShellQt REQUIRED)

add_executable(raye-new-year src/main.cpp src/bus.cpp src/place.cpp src/evening.cpp src/show.cpp src/news.cpp)
target_compile_definitions(raye-new-year PRIVATE TRANSLATION_DOMAIN="raye_new_year"
    PICTURES="${CMAKE_INSTALL_FULL_DATADIR}/raye-new-year/pictures/")
target_link_libraries(raye-new-year PRIVATE moments Qt6::Gui Qt6::Quick Qt6::DBus
    KF6::I18n KF6::I18nQml KF6::ConfigCore KF6::IdleTime LayerShellQt::Interface)
qt_add_resources(raye-new-year drawing PREFIX /raye/newyear BASE src/qml FILES
    src/qml/motion.js src/qml/Leaf.qml src/qml/Countdown.qml src/qml/Show.qml src/qml/Watch.qml)

qt_add_resources(raye-new-year window PREFIX /raye/newyear BASE news FILES news/News.qml)

install(TARGETS raye-new-year)
install(DIRECTORY news/pictures/ DESTINATION ${CMAKE_INSTALL_DATADIR}/raye-new-year/pictures)
install(FILES data/raye-new-year.conf DESTINATION lib/tmpfiles.d)
install(FILES data/org.raye.newyear.desktop DESTINATION ${CMAKE_INSTALL_DATADIR}/applications)
install(FILES data/raye-new-year.service data/raye-new-year.timer data/raye-new-year-late.service
    DESTINATION lib/systemd/user)
if(IS_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/po")
    ki18n_install(po)
endif()
