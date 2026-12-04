<?php
ini_set('memory_limit', '1G');

$request = $_POST; //cleanInputs($_POST);
if ($_SERVER['REQUEST_METHOD'] != 'POST' || !isset($request['func']) ||
    $request['func'] != 'set_muestra' || empty($request['dat']))
{
    header("HTTP/1.1 401 Unauthorized");
    header("Content-Type:application/json");
    exit;
}

header("HTTP/1.1 200 OK");
header("Content-Type:application/json");

if (isset($request['type']) && $request['type'] == 'gz') {
    $origData = gzuncompress($request['dat']);
    $procData = 1;
} else {
    $origData = base64_decode($request['dat']);
}
$fechaHoraJson = date('H_i_s');
//file_put_contents('./empty_data/'.$fechaHoraJson.'.json',$origData );
$procData = json_decode($origData, true);
if (empty($procData)) {
    echo json_encode([
        'status'  => 'ERR',
        'code'    => 'EMPTY_DATA',
        'message' => 'No hay datos en la muestra '.$procData
    ]);
    file_put_contents('./empty_data/'.$fechaHoraJson.'.log',$procData );
    exit;
}

$gateway = isset($request['gw']) ? $request['gw'] : '';
file_put_contents("./muestra$gateway.json", $origData);

echo json_encode([
    'status' => 'OK',
    'rows'   => count($procData),
]);

foreach ($procData as $key => $value) {
    file_put_contents("./equipos_json/$key.json", json_encode($value));
}


function cleanInputs($data)
{
    $clean_input = [];
    if (is_array($data)) {
        foreach ($data as $k => $v) {
            $clean_input[$k] = cleanInputs($v);
        }
    } else {
        if (get_magic_quotes_gpc()) {
            $data = trim(stripslashes($data));
        }
        $data = strip_tags($data);
        $clean_input = trim($data);
    }
    return $clean_input;
}
