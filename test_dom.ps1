$html = @"
<!DOCTYPE html>
<html>
<body>
<button id='myBtn' data-requires_lab='true' data-is_tle_specialization='true'></button>
<script>
    var btn = document.getElementById('myBtn');
    console.log("requires_lab:", btn.dataset.requires_lab);
    console.log("is_tle_specialization:", btn.dataset.is_tle_specialization);
    
    var fs = new ActiveXObject("Scripting.FileSystemObject");
    var f = fs.CreateTextFile("output.txt", true);
    f.WriteLine("requires_lab: " + btn.dataset.requires_lab);
    f.WriteLine("is_tle_specialization: " + btn.dataset.is_tle_specialization);
    f.Close();
</script>
</body>
</html>
"@

Set-Content -Path "test.html" -Value $html
# We can just use an IE COM object to parse HTML and run JS if needed, but it's easier to just use standard JS knowledge.
