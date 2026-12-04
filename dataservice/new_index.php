<?php
require_once '/home/redgps/commons/helpers/MemcachedHelper.php';

ini_set('memory_limit', '1G');

$request = $_POST; //cleanInputs($_POST);
if ($_SERVER['REQUEST_METHOD'] != 'POST' || !isset($request['func']) ||
    $request['func'] != 'set_muestra' || empty($request['stru']) ||
    empty($request['data']))
{
    header("HTTP/1.1 401 Unauthorized");
    header("Content-Type:application/json");
    exit;
}

header("HTTP/1.1 200 OK");
header("Content-Type:application/json");

$fechaHoraJson = date('H_i_s');
$recvData      = json_decode($request['data'], true);
if ( empty($recvData) ) {
    echo json_encode([
        'status'  => 'ERR',
        'code'    => 'EMPTY_DATA',
        'message' => 'No hay datos en la muestra '.json_encode($recvData)
    ]);
    file_put_contents('./empty_data/new_'.$fechaHoraJson.'.log', json_encode($recvData));
    exit;
}

echo json_encode([
    'status' => 'OK',
    'rows'   => count($recvData),
]);

$gateway = isset($request['gw']) ? $request['gw'] : 'solo';
file_put_contents("struct_gw$gateway.json", $request['stru']);

$struct = json_decode($request['stru'], true);
foreach ($recvData as $equipo => $data) {
    $output = [];
    foreach ($data as $key => $value) {
        $output[$struct[$key]] = $value;
    }

    // Si velocidad > 0 se genera/sobreescribe un json específico solo para esto
    // contiene Id, Fecha, Hora, Velocidad
    if ($output['velocidad'] > 17 || ($output['velocidad'] > 0 && $output['ignicion'] != '0') ||
        $output['idtipo_dato_gps'] == 14)
    {
        $output['last_with_speed'] = $output['fecha'] . ' ' . $output['hora'];

        $withSpeed = [
            'fecha'     => $output['fecha'],
            'hora'      => $output['hora'],
            'velocidad' => $output['velocidad'],
            'ignicion'  => $output['ignicion'],
        ];

        file_put_contents("./json_last_with_speed/$equipo.json", json_encode($withSpeed));
        #file_put_contents("./logsVelocidad/$equipo.log", 'Json Updated: ' . print_r($withSpeed,true));

    }
    #else {
    #    $lastWithSpeed = @json_decode(@file_get_contents("./json_last_with_speed/$equipo.json"), true);

    #    if (isset($lastWithSpeed['fecha'])) {
    #        $output['last_with_speed'] = $lastWithSpeed['fecha'] . ' ' . $lastWithSpeed['hora'];
    #    }

    #    $withSpeed = [
    #        'fecha'     => $output['fecha'],
    #        'hora'      => $output['hora'],
    #        'velocidad' => $output['velocidad'],
    #        'ignicion'  => $output['ignicion'],
    #    ];

        #file_put_contents("./logsVelocidad/$equipo.log", 'No actualizó el JSON, la data es: '. print_r($withSpeed,true));
    #}

    MemcachedHelper::setData($equipo, (object)$output);
    file_put_contents("./equipos_json/$equipo.json", json_encode($output));
    #file_put_contents("./logsVelocidad/$equipo.log", ' Json Valido ' . print_r($output,true));
}

unset($recvData);
